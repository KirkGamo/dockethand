"""Telling a key the provider refused, a model it did not find and a wrong address apart from a key
that was never set (#111): each client's status mapping, its connection check, and the loop carrying
the problem to the turn. Every provider is served from a fake transport; nothing reaches a network."""

import json
from typing import Any

import anthropic
import httpx
import httpx2
import pytest

from dockethand.agent.anthropic_client import AnthropicClient
from dockethand.agent.llm import (
	ADDRESS_NOT_FOUND,
	KEY_REJECTED,
	MODEL_NOT_FOUND,
	NO_KEY,
	PROVIDER_REFUSALS,
	RATE_LIMITED,
	SETUP_PROBLEMS,
	UNEXPECTED,
	UNREACHABLE,
	WORKS,
	ConnectionCheck,
	LLMNotConfigured,
	LLMRateLimited,
	LLMUnavailable,
	check_outcome,
)
from dockethand.agent.loop import Limits, run_turn
from dockethand.agent.openai_client import GENERIC, OpenAICompatibleClient
from dockethand.agent.tooling import ToolRegistry, UserContext
from tests.fakes.openai_server import KEY, MODEL, failure
from tests.fakes.store import FakeClock, MemoryStore

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
OLLAMA_BASE = "http://ollama.test:11434/v1"
NOT_FOUND_PAGE = "<html><body>404 page not found</body></html>"


class Recorder:
	"""Answers each request with the next response and keeps what was sent."""

	def __init__(self, *responses: Any) -> None:
		self.responses = list(responses)
		self.requests: list[Any] = []

	def __call__(self, request: Any) -> Any:
		self.requests.append(request)
		response = self.responses.pop(0)
		return response(request) if callable(response) else response


def gemini(api: Recorder, **kwargs: Any) -> OpenAICompatibleClient:
	return OpenAICompatibleClient(api_key=KEY, transport=httpx.MockTransport(api), **kwargs)


def ollama(api: Recorder, model: str = "llama-4") -> OpenAICompatibleClient:
	return OpenAICompatibleClient(
		api_key="", model=model, base_url=OLLAMA_BASE, provider=GENERIC, transport=httpx.MockTransport(api)
	)


def problem_of(client: OpenAICompatibleClient, status: int, body: Any) -> str | None:
	error = client.status_error(status, {}, body)
	assert isinstance(error, LLMNotConfigured)
	return error.reason


# The OpenAI-style client: which setup problem each answer is


@pytest.mark.parametrize(
	("status", "error"),
	[
		(401, {"message": "Unauthenticated", "status": "UNAUTHENTICATED"}),
		(403, {"message": "Permission denied", "status": "PERMISSION_DENIED"}),
		(400, {"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}),
	],
)
def test_a_key_the_provider_refuses_is_key_rejected(status: int, error: dict[str, Any]) -> None:
	client = gemini(Recorder())
	assert problem_of(client, status, [{"error": {"code": status, **error}}]) == KEY_REJECTED


@pytest.mark.parametrize(
	"body",
	[
		# Gemini
		[{"error": {"code": 404, "message": "models/gemini-9 is not found for API version v1beta"}}],
		# OpenAI
		{"error": {"message": "The model `gpt-9` does not exist", "code": "model_not_found"}},
		# Ollama
		{"error": {"message": 'model "llama-9" not found, try pulling it first', "type": "api_error"}},
	],
)
def test_a_404_about_a_model_is_model_not_found(body: Any) -> None:
	assert problem_of(gemini(Recorder()), 404, body) == MODEL_NOT_FOUND


@pytest.mark.parametrize("body", [None, {"detail": "Not Found"}, {"error": {"message": "Unknown path"}}])
def test_a_404_that_names_no_model_is_the_address(body: Any) -> None:
	assert problem_of(ollama(Recorder()), 404, body) == ADDRESS_NOT_FOUND


def test_a_key_no_header_can_carry_is_key_rejected() -> None:
	with pytest.raises(LLMNotConfigured) as raised:
		OpenAICompatibleClient(api_key="key\nwith a break")
	assert raised.value.reason == KEY_REJECTED
	assert "break" not in str(raised.value)


def test_a_404_html_page_during_a_turn_ends_it_as_the_address() -> None:
	api = Recorder(httpx.Response(404, headers={"content-type": "text/html"}, text=NOT_FOUND_PAGE))
	outcome = loop_turn(ollama(api))
	assert (outcome.error_code, outcome.setup_problem) == ("not_configured", ADDRESS_NOT_FOUND)


# The OpenAI-style client's connection check


def test_gemini_is_asked_about_its_one_model_with_a_request_that_generates_nothing() -> None:
	api = Recorder(
		httpx.Response(200, json={"id": f"models/{MODEL}", "object": "model", "owned_by": "google"})
	)
	assert gemini(api).check_connection() == ConnectionCheck(WORKS)
	[request] = api.requests
	assert request.method == "GET"
	assert str(request.url) == f"{GEMINI_BASE}/models/{MODEL}"
	assert request.content == b""
	assert request.headers["authorization"] == f"Bearer {KEY}"
	assert request.headers["accept"] == "application/json"


@pytest.mark.parametrize(
	("response", "outcome"),
	[
		(
			failure(
				400,
				{"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"},
			),
			KEY_REJECTED,
		),
		(failure(401, {"message": "Unauthenticated", "status": "UNAUTHENTICATED"}), KEY_REJECTED),
		(failure(403, {"message": "Permission denied", "status": "PERMISSION_DENIED"}), KEY_REJECTED),
		(failure(404, {"message": "models/gemini-9 is not found", "status": "NOT_FOUND"}), MODEL_NOT_FOUND),
		(httpx.Response(404, headers={"content-type": "text/html"}, text=NOT_FOUND_PAGE), ADDRESS_NOT_FOUND),
		(httpx.Response(200, headers={"content-type": "text/html"}, text="<html></html>"), ADDRESS_NOT_FOUND),
		(failure(429, {"message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}), RATE_LIMITED),
		(failure(503, {"message": "Overloaded", "status": "UNAVAILABLE"}), UNREACHABLE),
		(failure(400, {"message": "Something else", "status": "INVALID_ARGUMENT"}), UNEXPECTED),
	],
)
def test_gemini_check_outcomes(response: httpx.Response, outcome: str) -> None:
	api = Recorder(response)
	check = gemini(api).check_connection()
	assert check.outcome == outcome
	assert len(api.requests) == 1


def test_a_check_that_cannot_connect_is_unreachable() -> None:
	def refuse(request: httpx.Request) -> httpx.Response:
		raise httpx.ConnectError("no route to host")

	assert gemini(Recorder(refuse)).check_connection().outcome == UNREACHABLE


def test_a_key_echoed_back_is_left_out_of_the_detail() -> None:
	api = Recorder(failure(403, {"message": f"key {KEY} is blocked", "status": "PERMISSION_DENIED"}))
	check = gemini(api).check_connection()
	assert check.outcome == KEY_REJECTED
	assert KEY not in check.detail and "[key]" in check.detail


def test_a_model_name_is_sent_as_one_path_segment() -> None:
	api = Recorder(httpx.Response(200, json={"id": "x"}))
	gemini(api, model="tuned/a b").check_connection()
	assert api.requests[0].url.raw_path.endswith(b"/models/tuned%2Fa%20b")


@pytest.mark.parametrize("listed", ["llama-4", "library/llama-4"])
def test_another_server_lists_its_models_and_the_model_is_looked_for(listed: str) -> None:
	api = Recorder(httpx.Response(200, json={"object": "list", "data": [{"id": "qwen-3"}, {"id": listed}]}))
	assert ollama(api).check_connection() == ConnectionCheck(WORKS)
	[request] = api.requests
	assert (request.method, str(request.url)) == ("GET", f"{OLLAMA_BASE}/models")
	# No key is set for this server, so none is sent.
	assert "authorization" not in request.headers


def test_a_model_missing_from_the_list_is_not_found() -> None:
	api = Recorder(httpx.Response(200, json={"object": "list", "data": [{"id": "qwen-3"}]}))
	assert ollama(api).check_connection().outcome == MODEL_NOT_FOUND


@pytest.mark.parametrize(
	("response", "outcome"),
	[
		(httpx.Response(404, text="404 page not found"), ADDRESS_NOT_FOUND),
		(httpx.Response(200, json={"object": "list"}), UNEXPECTED),
		(httpx.Response(401, json={"error": {"message": "Invalid token"}}), KEY_REJECTED),
	],
)
def test_other_list_answers(response: httpx.Response, outcome: str) -> None:
	assert ollama(Recorder(response)).check_connection().outcome == outcome


# The Anthropic client


def anthropic_client(api: Recorder, **kwargs: Any) -> AnthropicClient:
	http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
	return AnthropicClient(api_key="test-key", http_client=http_client, sleep=lambda s: None, **kwargs)


def anthropic_error(status: int, error_type: str, message: str = "no") -> httpx2.Response:
	return httpx2.Response(status, json={"type": "error", "error": {"type": error_type, "message": message}})


def stream_turn(client: Any) -> None:
	client.stream_turn(
		system="s",
		messages=(),
		tools=(),
		on_text=lambda text: None,
		on_reset=lambda: None,
		should_stop=lambda: False,
		timeout=30.0,
	)


@pytest.mark.parametrize(
	("status", "error_type", "message", "problem"),
	[
		(401, "authentication_error", "invalid x-api-key", KEY_REJECTED),
		(403, "permission_error", "Your API key does not have permission", KEY_REJECTED),
		(404, "not_found_error", "model: claude-nine", MODEL_NOT_FOUND),
		(404, "not_found_error", "Not found", ADDRESS_NOT_FOUND),
	],
)
def test_anthropic_errors_carry_the_setup_problem(
	status: int, error_type: str, message: str, problem: str
) -> None:
	with pytest.raises(LLMNotConfigured) as raised:
		stream_turn(anthropic_client(Recorder(anthropic_error(status, error_type, message))))
	assert raised.value.reason == problem
	assert "test-key" not in str(raised.value)


def test_anthropic_checks_the_model_with_the_models_api() -> None:
	model = {
		"type": "model",
		"id": "claude-opus-5-5",
		"display_name": "Claude Opus 5.5",
		"created_at": "2026-10-01T00:00:00Z",
	}
	api = Recorder(httpx2.Response(200, json=model))
	assert anthropic_client(api).check_connection() == ConnectionCheck(WORKS)
	[request] = api.requests
	assert (request.method, request.url.path) == ("GET", "/v1/models/claude-opus-5-5")
	assert request.content == b""


@pytest.mark.parametrize(
	("response", "outcome"),
	[
		(anthropic_error(401, "authentication_error", "invalid x-api-key"), KEY_REJECTED),
		(anthropic_error(403, "permission_error"), KEY_REJECTED),
		(anthropic_error(404, "not_found_error", "model: claude-nine"), MODEL_NOT_FOUND),
		(anthropic_error(404, "not_found_error", "Not found"), ADDRESS_NOT_FOUND),
		(anthropic_error(429, "rate_limit_error"), RATE_LIMITED),
		(anthropic_error(529, "overloaded_error"), UNREACHABLE),
		(anthropic_error(400, "invalid_request_error"), UNEXPECTED),
	],
)
def test_anthropic_check_outcomes(response: httpx2.Response, outcome: str) -> None:
	api = Recorder(response)
	check = anthropic_client(api).check_connection()
	assert check.outcome == outcome
	assert "test-key" not in check.detail
	# The client never retries on its own, so one click is one request.
	assert len(api.requests) == 1


def test_anthropic_check_that_cannot_connect_is_unreachable() -> None:
	def refuse(request: httpx2.Request) -> httpx2.Response:
		raise httpx2.ConnectError("no route to host")

	assert anthropic_client(Recorder(refuse)).check_connection().outcome == UNREACHABLE


# Shared pieces


def test_the_provider_refusals_are_the_setup_problems_but_a_missing_key() -> None:
	assert SETUP_PROBLEMS - PROVIDER_REFUSALS == {NO_KEY}


@pytest.mark.parametrize(
	("error", "outcome"),
	[
		(LLMNotConfigured("x", reason=MODEL_NOT_FOUND), MODEL_NOT_FOUND),
		(LLMNotConfigured("x"), UNEXPECTED),
		(LLMRateLimited("x"), RATE_LIMITED),
		(LLMUnavailable("x"), UNREACHABLE),
		(RuntimeError("x"), UNEXPECTED),
	],
)
def test_check_outcome_of_each_client_error(error: Exception, outcome: str) -> None:
	assert check_outcome(error).outcome == outcome


# The loop carries the problem to the turn


USER = UserContext("jo@example.com", "Jo Bloggs", ("Stock User",), "Tasman Ridge", "NZD", "Pacific/Auckland")


class Refusing:
	def __init__(self, error: Exception) -> None:
		self.error = error

	def stream_turn(self, **kwargs: Any) -> Any:
		raise self.error


def loop_turn(client: Any, store: MemoryStore | None = None):
	return run_turn(
		session_id="ses_1",
		turn_id="turn_1",
		user=USER,
		system="You are Dockethand.",
		user_text="How many M20 bolts?",
		page=None,
		llm=client,
		registry=ToolRegistry(),
		store=store or MemoryStore(),
		emit=lambda event: None,
		limits=Limits(),
		clock=FakeClock(),
	)


@pytest.mark.parametrize("problem", sorted(SETUP_PROBLEMS))
def test_the_turn_records_which_setup_problem_ended_it(problem: str) -> None:
	store = MemoryStore()
	outcome = loop_turn(Refusing(LLMNotConfigured("refused", reason=problem)), store)
	assert (outcome.error_code, outcome.setup_problem, outcome.retryable) == (
		"not_configured",
		problem,
		False,
	)
	assert store.results["turn_1"].setup_problem == problem


@pytest.mark.parametrize(
	"error", [LLMNotConfigured("provider gemini is not configured"), LLMUnavailable("down"), LLMRateLimited()]
)
def test_other_endings_record_no_setup_problem(error: Exception) -> None:
	assert loop_turn(Refusing(error)).setup_problem is None


def test_the_users_event_is_the_same_whatever_the_problem() -> None:
	events: list[dict[str, Any]] = []
	for problem in (NO_KEY, KEY_REJECTED, MODEL_NOT_FOUND):
		run_turn(
			session_id="ses_1",
			turn_id=f"turn_{problem}",
			user=USER,
			system="s",
			user_text="How many M20 bolts?",
			page=None,
			llm=Refusing(LLMNotConfigured("x", reason=problem)),
			registry=ToolRegistry(),
			store=MemoryStore(),
			emit=events.append,
			limits=Limits(),
			clock=FakeClock(),
		)
	failed = [event for event in events if event["type"] == "turn_failed"]
	assert len(failed) == 3
	shapes = {json.dumps({k: v for k, v in event.items() if k not in ("turn", "seq")}) for event in failed}
	assert len(shapes) == 1
	assert all(problem not in shape for shape in shapes for problem in SETUP_PROBLEMS)
