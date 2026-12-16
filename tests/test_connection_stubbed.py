"""The "Test the connection" button's endpoint (dockethand/connection.py) and the client builder's
setup problems (dockethand/clients.py), against a stand-in `frappe`. No request leaves the test: the
client is a stand-in that reports a prepared outcome."""

import importlib
import json
import sys
import types
from collections.abc import Iterator
from typing import Any

import pytest

from dockethand.agent.llm import (
	ADDRESS_NOT_FOUND,
	KEY_REJECTED,
	MODEL_NOT_FOUND,
	NO_KEY,
	RATE_LIMITED,
	UNEXPECTED,
	UNREACHABLE,
	WORKS,
	ConnectionCheck,
	LLMNotConfigured,
)
from dockethand.agent.loop import Limits

KEY = "sk-test-key-that-must-never-be-shown"
STUBBED = ("dockethand.connection", "dockethand.clients", "dockethand.readiness", "dockethand.settings")


class FakePermissionError(Exception):
	pass


class Site:
	def __init__(self) -> None:
		self.user = "Administrator"
		self.model = ""
		self.logged: list[tuple[str, str]] = []
		self.roles = {"admin@example.com": ["System Manager"], "kiri@example.com": ["Dockethand User"]}


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
	state = Site()
	fake = types.ModuleType("frappe")
	fake.PermissionError = FakePermissionError
	fake.whitelisted: dict[str, list[str]] = {}

	def whitelist(methods: list[str] | None = None, **kwargs: Any):
		def register(fn):
			fake.whitelisted[fn.__name__] = methods
			return fn

		return register

	fake.whitelist = whitelist
	fake.session = types.SimpleNamespace(user="Administrator")
	fake.get_roles = lambda user=None: state.roles.get(user or fake.session.user, ["All"])
	fake.get_single = lambda doctype: types.SimpleNamespace(model=state.model)
	fake.log_error = lambda title, message: state.logged.append((title, message))
	fake.utils = types.SimpleNamespace(cint=lambda v: int(v or 0), flt=lambda v: float(v or 0))
	limiter = types.ModuleType("frappe.rate_limiter")
	limiter.limits: list[dict[str, Any]] = []

	def rate_limit(**kwargs: Any):
		limiter.limits.append(kwargs)
		return lambda fn: fn

	limiter.rate_limit = rate_limit
	fake.rate_limiter = limiter
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.setitem(sys.modules, "frappe.rate_limiter", limiter)
	for name in STUBBED:
		monkeypatch.delitem(sys.modules, name, raising=False)
	before = set(sys.modules)
	state.frappe = fake
	yield state
	for name in set(sys.modules) - before:
		sys.modules.pop(name, None)


def config(**changes: Any) -> Any:
	settings = importlib.import_module("dockethand.settings")
	values = {
		"enabled": True,
		"provider": "gemini",
		"model": "gemini-3.5-flash-lite",
		"effort": "low",
		"base_url": "",
		"anthropic_fallbacks": True,
		"limits": Limits(),
		"messages_per_hour": 30,
		"action_expiry_minutes": 30,
		"allowed_doctypes": {},
		"allowed_reports": frozenset(),
		"api_key": KEY,
		"settings_provider": "gemini",
	}
	values.update(changes)
	return settings.Config(**values)


WORKED = ConnectionCheck(WORKS)


class FakeClient:
	def __init__(self, check: ConnectionCheck) -> None:
		self.check = check
		self.checked = 0
		self.closed = False

	def check_connection(self) -> ConnectionCheck:
		self.checked += 1
		return self.check

	def close(self) -> None:
		self.closed = True


def connection(
	site: Site,
	monkeypatch: pytest.MonkeyPatch,
	settings: Any,
	check: ConnectionCheck = WORKED,
	replay: bool = False,
) -> tuple[Any, list[tuple[str, str]], FakeClient]:
	module = importlib.import_module("dockethand.connection")
	built: list[tuple[str, str]] = []
	client = FakeClient(check)

	def new_client(provider: str, model: str, config: Any) -> FakeClient:
		built.append((provider, model))
		return client

	monkeypatch.setattr(module, "load_config", lambda: settings)
	monkeypatch.setattr(module, "replay_on", lambda: replay)
	monkeypatch.setattr(module, "new_client", new_client)
	return module, built, client


def test_it_is_post_only_and_rate_limited_per_user(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	connection(site, monkeypatch, config())
	assert site.frappe.whitelisted["test_connection"] == ["POST"]
	[limit] = site.frappe.rate_limiter.limits
	assert limit["user_based"] is True and limit["ip_based"] is False


@pytest.mark.parametrize("user", ["kiri@example.com", "Guest"])
def test_anyone_but_a_system_manager_is_refused_before_any_request(
	site: Site, monkeypatch: pytest.MonkeyPatch, user: str
) -> None:
	module, built, _ = connection(site, monkeypatch, config())
	site.frappe.session.user = user
	with pytest.raises(FakePermissionError):
		module.test_connection()
	assert built == []


@pytest.mark.parametrize("user", ["Administrator", "admin@example.com"])
def test_a_system_manager_gets_the_outcome_in_words(
	site: Site, monkeypatch: pytest.MonkeyPatch, user: str
) -> None:
	module, built, client = connection(site, monkeypatch, config())
	site.frappe.session.user = user
	answer = module.test_connection()
	assert answer == {
		"outcome": "works",
		"message": "The connection works: Gemini accepted the request for the model gemini-3.5-flash-lite.",
	}
	assert built == [("gemini", "gemini-3.5-flash-lite")]
	assert (client.checked, client.closed) == (1, True)


def test_the_saved_model_is_tested(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	module, built, _ = connection(site, monkeypatch, config())
	site.model = " gemini-x "
	assert "gemini-x" in module.test_connection()["message"]
	assert built == [("gemini", "gemini-x")]


@pytest.mark.parametrize(
	("outcome", "words"),
	[
		(
			KEY_REJECTED,
			"Gemini did not accept the key. Check API key, or the GEMINI_API_KEY environment variable.",
		),
		(MODEL_NOT_FOUND, "Gemini did not find the model gemini-3.5-flash-lite. Check the model name."),
		(
			ADDRESS_NOT_FOUND,
			"Nothing was found at the provider's address for the model gemini-3.5-flash-lite.",
		),
		(UNREACHABLE, "Dockethand couldn't reach Gemini."),
		(RATE_LIMITED, "Gemini accepted the key but is limiting requests just now."),
		(UNEXPECTED, "Gemini answered in a way Dockethand doesn't recognise. The Error Log has the details."),
	],
)
def test_each_outcome_is_said_in_words_without_the_key(
	site: Site, monkeypatch: pytest.MonkeyPatch, outcome: str, words: str
) -> None:
	detail = "gemini answered HTTP 400: [key] was refused"
	module, _, _ = connection(site, monkeypatch, config(), ConnectionCheck(outcome, detail))
	answer = module.test_connection()
	assert answer["outcome"] == outcome
	assert words in answer["message"]
	assert set(answer) == {"outcome", "message"}
	assert KEY not in json.dumps(answer)
	assert detail not in json.dumps(answer)
	# The provider's own words go to the Error Log, for what the sentence cannot explain.
	assert site.logged == (
		[("Dockethand connection test", detail)] if outcome in (UNEXPECTED, UNREACHABLE) else []
	)


def test_an_openai_compatible_server_is_named_plainly(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	settings = config(
		provider="openai_compatible",
		settings_provider="openai_compatible",
		base_url="http://ollama:11434/v1",
		api_key="",
	)
	site.model = "llama-4"
	for outcome, words in (
		(KEY_REJECTED, "The model server did not accept the key. Check API key."),
		(ADDRESS_NOT_FOUND, "Nothing was found at http://ollama:11434/v1 for the model llama-4."),
	):
		module, built, _ = connection(site, monkeypatch, settings, ConnectionCheck(outcome))
		assert words in module.test_connection()["message"]
	# An OpenAI-compatible server may need no key.
	assert built == [("openai_compatible", "llama-4")]


@pytest.mark.parametrize(
	("changes", "replay", "outcome"),
	[
		({}, True, "replay"),
		({"provider": "scripted", "settings_provider": "scripted"}, False, "scripted"),
		({"api_key": ""}, False, NO_KEY),
		({"provider": "openai_compatible", "settings_provider": "openai_compatible"}, False, "no_base_url"),
	],
)
def test_no_request_when_nothing_would_be_called(
	site: Site, monkeypatch: pytest.MonkeyPatch, changes: dict, replay: bool, outcome: str
) -> None:
	module, built, _ = connection(site, monkeypatch, config(**changes), replay=replay)
	answer = module.test_connection()
	assert answer["outcome"] == outcome
	assert answer["message"].endswith(".")
	assert built == []


def test_no_model_means_no_request(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	settings = config(
		provider="openai_compatible", settings_provider="openai_compatible", base_url="http://ollama:11434/v1"
	)
	module, built, _ = connection(site, monkeypatch, settings)
	assert module.test_connection()["outcome"] == "no_model"
	assert built == []


def test_replay_and_scripted_say_no_model_is_called(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	module, _, _ = connection(site, monkeypatch, config(), replay=True)
	assert "calls no model" in module.test_connection()["message"]
	module, _, _ = connection(site, monkeypatch, config(provider="scripted", settings_provider="scripted"))
	assert "calls no model" in module.test_connection()["message"]


def test_a_key_no_header_can_carry_is_reported_as_not_accepted(
	site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
	module, _, _ = connection(site, monkeypatch, config())

	def refuse(*args: Any) -> None:
		raise LLMNotConfigured("the API key has characters an HTTP header cannot carry", reason=KEY_REJECTED)

	monkeypatch.setattr(module, "new_client", refuse)
	assert module.test_connection()["outcome"] == KEY_REJECTED


def test_every_message_is_plain(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
	module = importlib.import_module("dockethand.connection")
	for outcome in (
		WORKS,
		KEY_REJECTED,
		MODEL_NOT_FOUND,
		ADDRESS_NOT_FOUND,
		UNREACHABLE,
		RATE_LIMITED,
		UNEXPECTED,
		NO_KEY,
		"no_model",
		"no_base_url",
		"scripted",
		"replay",
	):
		for provider in ("gemini", "anthropic", "openai_compatible"):
			message = module.outcome_message(outcome, provider, "m", "")
			assert message[0].isupper() and message.endswith(".") and "!" not in message
			assert "openai_compatible" not in message


# The client builder records why a turn could not reach its model


@pytest.mark.parametrize(
	("provider", "changes", "problem"),
	[
		("gemini", {"api_key": ""}, NO_KEY),
		("anthropic", {"api_key": "", "provider": "anthropic", "settings_provider": "anthropic"}, NO_KEY),
		# The settings now name another provider: not a missing key.
		("anthropic", {}, None),
		(
			"openai_compatible",
			{"provider": "openai_compatible", "settings_provider": "openai_compatible"},
			None,
		),
	],
)
def test_an_unavailable_client_says_when_only_the_key_is_missing(
	site: Site, provider: str, changes: dict, problem: str | None
) -> None:
	clients = importlib.import_module("dockethand.clients")
	client = clients.build_client(provider, "a-model", config(**changes))
	assert isinstance(client, clients.UnavailableClient)
	with pytest.raises(LLMNotConfigured) as raised:
		client.stream_turn()
	assert raised.value.reason == problem


def test_a_key_no_header_can_carry_becomes_an_unavailable_client(site: Site) -> None:
	clients = importlib.import_module("dockethand.clients")
	client = clients.build_client("gemini", "gemini-3.5-flash-lite", config(api_key="bad\nkey"))
	assert isinstance(client, clients.UnavailableClient)
	with pytest.raises(LLMNotConfigured) as raised:
		client.stream_turn()
	assert raised.value.reason == KEY_REJECTED
	assert "bad" not in str(raised.value)
