"""The checklist on Dockethand Settings (dockethand/readiness.py), against a stand-in for frappe."""

import importlib
import json
import sys
import types
from collections.abc import Iterator
from dataclasses import replace

import pytest

KEY = "sk-test-0123456789-never-shown"
ROLE = "Dockethand User"


class FakePermissionError(Exception):
	pass


@pytest.fixture
def readiness(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	fake = types.ModuleType("frappe")
	fake.PermissionError = FakePermissionError
	fake.whitelist = lambda *args, **kwargs: lambda fn: fn
	fake.session = types.SimpleNamespace(user="admin@example.com")
	fake.roles = {"admin@example.com": ["System Manager", "All"], "kiri@example.com": [ROLE, "All"]}
	fake.get_roles = lambda user=None: fake.roles.get(user or fake.session.user, ["All"])
	monkeypatch.setitem(sys.modules, "frappe", fake)
	for name in ("dockethand.readiness", "dockethand.access", "dockethand.settings"):
		monkeypatch.delitem(sys.modules, name, raising=False)
	before = set(sys.modules)
	module = importlib.import_module("dockethand.readiness")
	yield module
	# Modules imported against the stand-in must not outlive it.
	for name in set(sys.modules) - before:
		sys.modules.pop(name, None)


def ready(module: types.ModuleType, **changes) -> object:
	facts = module.Facts(
		enabled=True,
		provider="gemini",
		model="gemini-3.5-flash-lite",
		has_key=True,
		has_base_url=False,
		replay=False,
		readable_doctypes=27,
		allowed_reports=7,
		users=4,
	)
	return replace(facts, **changes)


def codes(module: types.ModuleType, **changes) -> list[str]:
	return [piece["code"] for piece in module.missing(ready(module, **changes))]


def test_a_site_that_can_answer_shows_nothing(readiness: types.ModuleType) -> None:
	assert readiness.missing(ready(readiness)) == []


def test_switched_off(readiness: types.ModuleType) -> None:
	[piece] = readiness.missing(ready(readiness, enabled=False))
	assert piece == {
		"code": "disabled",
		"message": "Dockethand is switched off. Tick Enabled below to turn it on.",
		"fix": {"label": "Go to Enabled", "field": "enabled"},
	}


@pytest.mark.parametrize(
	"provider,variable", [("gemini", "GEMINI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY")]
)
def test_a_key_is_missing_for_a_provider_that_needs_one(
	readiness: types.ModuleType, provider: str, variable: str
) -> None:
	[piece] = readiness.missing(ready(readiness, provider=provider, has_key=False))
	assert piece["code"] == "no_key"
	assert piece["fix"] == {"label": "Go to API key", "field": "api_key"}
	assert variable in piece["message"]
	assert readiness.PROVIDER_NAMES[provider] in piece["message"]


def test_scripted_needs_no_model_key_or_address(readiness: types.ModuleType) -> None:
	assert codes(readiness, provider="scripted", model="scripted", has_key=False) == []


def test_replay_answers_without_a_key(readiness: types.ModuleType) -> None:
	assert codes(readiness, replay=True, has_key=False) == []
	assert codes(readiness, replay=True, provider="openai_compatible", model="", has_key=False) == []


def test_openai_compatible_needs_a_model_and_an_address_but_no_key(readiness: types.ModuleType) -> None:
	base = {"provider": "openai_compatible", "has_key": False}
	assert codes(readiness, **base, model="", has_base_url=False) == ["no_model", "no_base_url"]
	assert codes(readiness, **base, model="llama-4", has_base_url=False) == ["no_base_url"]
	assert codes(readiness, **base, model="", has_base_url=True) == ["no_model"]
	assert codes(readiness, **base, model="llama-4", has_base_url=True) == []


def test_no_model(readiness: types.ModuleType) -> None:
	[piece] = readiness.missing(ready(readiness, provider="openai_compatible", model="", has_base_url=True))
	assert piece == {
		"code": "no_model",
		"message": "No model is chosen. Pick a provider and enter a model below.",
		"fix": {"label": "Go to Model", "field": "model"},
	}


def test_no_base_url(readiness: types.ModuleType) -> None:
	[piece] = readiness.missing(ready(readiness, provider="openai_compatible", model="llama-4"))
	assert piece == {
		"code": "no_base_url",
		"message": "No base URL is set for the OpenAI-compatible provider. "
		"Enter the address of the model server in Base URL below.",
		"fix": {"label": "Go to Base URL", "field": "base_url"},
	}
	# The provider's internal code is never shown.
	assert "openai_compatible" not in piece["message"]


def test_nothing_may_be_read(readiness: types.ModuleType) -> None:
	[piece] = readiness.missing(ready(readiness, readable_doctypes=0, allowed_reports=0))
	assert piece == {
		"code": "nothing_readable",
		"message": "Dockethand may not read any records or reports. "
		"Add what it may read under Record types or Reports below.",
		"fix": {"label": "Go to Record types", "field": "allowed_doctypes"},
	}


def test_reports_alone_are_something_to_read(readiness: types.ModuleType) -> None:
	assert codes(readiness, readable_doctypes=0, allowed_reports=1) == []


def test_record_types_alone_are_something_to_read(readiness: types.ModuleType) -> None:
	assert codes(readiness, readable_doctypes=1, allowed_reports=0) == []


def test_only_administrator_holds_the_role(readiness: types.ModuleType) -> None:
	[piece] = readiness.missing(ready(readiness, users=0))
	assert piece == {
		"code": "no_users",
		"message": "Only Administrator can use Dockethand so far. "
		"Give the Dockethand User role to the people who should use it.",
		"fix": {"label": "Open the user list", "doctype": "User"},
	}


def test_a_fresh_install_without_a_key_or_users_lists_both_in_order(readiness: types.ModuleType) -> None:
	facts = {"readable_doctypes": 0, "allowed_reports": 0, "users": 0}
	assert codes(readiness, enabled=False, has_key=False, **facts) == [
		"disabled",
		"no_key",
		"nothing_readable",
		"no_users",
	]


def test_every_message_is_one_or_two_plain_sentences(readiness: types.ModuleType) -> None:
	pieces = readiness.missing(
		ready(readiness, enabled=False, has_key=False, readable_doctypes=0, allowed_reports=0, users=0)
	) + readiness.missing(ready(readiness, provider="openai_compatible", model=""))
	for piece in pieces:
		assert piece["message"].endswith(".")
		assert "!" not in piece["message"]
		assert piece["fix"]["label"][0].isupper()


def _config(module: types.ModuleType, **changes) -> object:
	from dockethand.agent.loop import Limits

	settings = sys.modules["dockethand.settings"]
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
		"allowed_doctypes": {"Item": settings.AllowedDocType("Item")},
		"allowed_reports": frozenset(),
		"api_key": KEY,
		"settings_provider": "gemini",
	}
	values.update(changes)
	return settings.Config(**values)


def _site(
	monkeypatch: pytest.MonkeyPatch,
	module: types.ModuleType,
	config: object,
	model: str = "",
	replay: bool = False,
	holders: tuple[str, ...] = ("kiri@example.com",),
	enabled_users: int | None = None,
) -> dict:
	frappe = sys.modules["frappe"]
	seen: dict = {}

	def get_all(doctype: str, filters: dict, pluck: str, distinct: bool) -> list[str]:
		seen["has_role"] = (doctype, filters)
		return list(holders)

	def count(doctype: str, filters: dict) -> int:
		seen["user"] = (doctype, filters)
		return len(holders) if enabled_users is None else enabled_users

	frappe.get_all = get_all
	frappe.db = types.SimpleNamespace(count=count)
	frappe.get_single = lambda doctype: types.SimpleNamespace(model=model)
	monkeypatch.setattr(module, "load_config", lambda: config)
	monkeypatch.setattr(module, "replay_on", lambda: replay)
	return seen


def test_the_facts_say_only_whether_a_key_is_present(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	_site(monkeypatch, readiness, _config(readiness))
	facts = readiness.gather()
	assert facts.has_key is True
	assert KEY not in repr(facts)
	assert readiness.missing_pieces() == []


def test_no_key_value_reaches_the_result(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	# Everything else missing, so every other message is built, while a key is stored.
	config = _config(
		readiness,
		enabled=False,
		allowed_doctypes={},
		provider="openai_compatible",
		settings_provider="openai_compatible",
		model="",
	)
	_site(monkeypatch, readiness, config, holders=())
	result = readiness.missing_pieces()
	assert [piece["code"] for piece in result] == [
		"disabled",
		"no_model",
		"no_base_url",
		"nothing_readable",
		"no_users",
	]
	assert KEY not in json.dumps(result)


def test_the_settings_provider_is_checked_while_replay_stands_in(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	config = _config(readiness, provider="scripted", model="replay", api_key="")
	_site(monkeypatch, readiness, config, replay=True)
	facts = readiness.gather()
	assert facts.provider == "gemini"
	assert facts.model == "gemini-3.5-flash-lite"
	assert facts.replay is True
	assert readiness.missing_pieces() == []


def test_a_blank_model_means_the_providers_default(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	_site(monkeypatch, readiness, _config(readiness, settings_provider="anthropic"), model="  ")
	assert readiness.gather().model == "claude-opus-5-5"


def test_a_comment_row_alone_lets_nothing_be_read(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	settings = sys.modules["dockethand.settings"]
	config = _config(readiness, allowed_doctypes={"Comment": settings.AllowedDocType("Comment", True)})
	_site(monkeypatch, readiness, config)
	assert [piece["code"] for piece in readiness.missing_pieces()] == ["nothing_readable"]


def test_a_comment_row_and_one_report_leave_nothing_missing(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	settings = sys.modules["dockethand.settings"]
	config = _config(
		readiness,
		allowed_doctypes={"Comment": settings.AllowedDocType("Comment", True)},
		allowed_reports=frozenset({"Stock Balance"}),
	)
	_site(monkeypatch, readiness, config)
	facts = readiness.gather()
	assert (facts.readable_doctypes, facts.allowed_reports) == (0, 1)
	assert readiness.missing_pieces() == []


def test_only_enabled_desk_users_other_than_administrator_count(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	seen = _site(monkeypatch, readiness, _config(readiness), enabled_users=0)
	assert [piece["code"] for piece in readiness.missing_pieces()] == ["no_users"]
	doctype, filters = seen["has_role"]
	assert doctype == "Has Role"
	assert filters["role"] == ROLE
	assert filters["parenttype"] == "User"
	assert filters["parent"] == ["not in", ("Administrator", "Guest")]
	doctype, filters = seen["user"]
	assert doctype == "User"
	assert filters == {"name": ["in", ["kiri@example.com"]], "enabled": 1, "user_type": "System User"}


def test_no_role_holders_skips_the_user_count(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	seen = _site(monkeypatch, readiness, _config(readiness), holders=())
	assert readiness.gather().users == 0
	assert "user" not in seen


def test_anyone_but_a_system_manager_gets_a_permission_error(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	_site(monkeypatch, readiness, _config(readiness, enabled=False), holders=())
	frappe = sys.modules["frappe"]
	frappe.session.user = "kiri@example.com"
	with pytest.raises(FakePermissionError):
		readiness.missing_pieces()
	frappe.session.user = "Guest"
	with pytest.raises(FakePermissionError):
		readiness.missing_pieces()


def test_administrator_and_system_managers_may_see_it(
	readiness: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	_site(monkeypatch, readiness, _config(readiness, enabled=False))
	frappe = sys.modules["frappe"]
	for user in ("Administrator", "admin@example.com"):
		frappe.session.user = user
		assert [piece["code"] for piece in readiness.missing_pieces()] == ["disabled"]
