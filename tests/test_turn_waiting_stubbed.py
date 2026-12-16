"""A turn whose job waits in the queue (#105), against a stand-in `frappe`: `get_session` says it is
waiting and when its time runs out, and once that time has passed without a worker it is shown, and
closed, as never started rather than as an unexpected error."""

import importlib
import types
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.test_writes_stubbed import stub  # noqa: F401  (pytest fixture)

NOW = datetime(2026, 12, 16, 1, 0, tzinfo=UTC)
TIMEOUT = 20


def turn_row(**fields: Any) -> types.SimpleNamespace:
	values = {
		"name": "turn_aaaaaaaaaaaaaaaa",
		"status": "Running",
		"started_at": NOW,
		"ended_at": None,
		"job_started_at": None,
		"user_text": "How many M20 bolts?",
		"page": None,
		"activity": None,
		"answer_text": None,
		"refs": None,
		"error_code": None,
		"error_message": None,
		"retryable": 0,
		"last_seq": 0,
	}
	return types.SimpleNamespace(**(values | fields))


@pytest.fixture
def api(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
	module = importlib.import_module("dockethand.api")
	monkeypatch.setattr(module, "from_db", lambda value: value)
	monkeypatch.setattr(module, "read_snapshot", lambda turn: None)
	module.stopped = set()
	monkeypatch.setattr(module, "stop_requested", lambda turn: turn in module.stopped)
	module.clock = NOW
	monkeypatch.setattr(module, "utcnow", lambda: module.clock)
	return module


def config() -> Any:
	return types.SimpleNamespace(limits=types.SimpleNamespace(turn_timeout_seconds=TIMEOUT))


def at(api: Any, seconds: float) -> None:
	api.clock = NOW + timedelta(seconds=seconds)


def test_a_turn_no_worker_has_picked_up_is_waiting_with_its_deadline(api: Any) -> None:
	at(api, 5)
	payload = api._turn_payload(turn_row(), config())
	assert payload["status"] == "running"
	assert payload["waiting"] is True
	assert payload["deadline"] == api.iso_utc(NOW + timedelta(seconds=TIMEOUT))
	assert payload["error"] is None


def test_a_turn_a_worker_picked_up_is_not_waiting(api: Any) -> None:
	at(api, 5)
	payload = api._turn_payload(turn_row(job_started_at=NOW + timedelta(seconds=1)), config())
	assert payload["status"] == "running"
	assert payload["waiting"] is False
	assert payload["deadline"] is not None


def test_at_its_deadline_a_turn_that_never_started_failed_because_the_server_was_busy(api: Any) -> None:
	at(api, TIMEOUT)
	payload = api._turn_payload(turn_row(), config())
	assert payload["status"] == "failed"
	assert payload["waiting"] is False
	assert payload["deadline"] is None
	assert payload["error"] == {
		"code": "not_started",
		"message": api.failure_message("not_started"),
		"retryable": True,
	}
	assert "busy" in payload["error"]["message"]
	assert "ask" not in payload["error"]["message"].lower()


def test_a_started_turn_past_its_deadline_is_still_running_until_the_grace_ends(api: Any) -> None:
	started = turn_row(job_started_at=NOW + timedelta(seconds=1))
	at(api, TIMEOUT + api.DEAD_TURN_GRACE_SECONDS)
	assert api._turn_payload(started, config())["status"] == "running"
	at(api, TIMEOUT + api.DEAD_TURN_GRACE_SECONDS + 1)
	payload = api._turn_payload(started, config())
	assert payload["status"] == "failed"
	assert payload["error"]["code"] == "internal"


def test_a_turn_that_never_started_is_never_shown_as_an_unexpected_error(api: Any) -> None:
	at(api, TIMEOUT + api.DEAD_TURN_GRACE_SECONDS + 600)
	assert api._turn_payload(turn_row(), config())["error"]["code"] == "not_started"


def test_a_finished_turn_is_not_waiting(api: Any) -> None:
	at(api, 5)
	payload = api._turn_payload(
		turn_row(status="Failed", error_code="not_started", error_message="Busy.", retryable=1), config()
	)
	assert payload["waiting"] is False
	assert payload["deadline"] is None
	assert payload["error"] == {"code": "not_started", "message": "Busy.", "retryable": True}


def test_closing_a_turn_that_never_started_stores_why(api: Any, monkeypatch: pytest.MonkeyPatch) -> None:
	writes: list[tuple[str, str, Any]] = []
	stops: list[str] = []
	monkeypatch.setattr(api.frappe.db, "set_value", lambda *args: writes.append(args), raising=False)
	monkeypatch.setattr(api, "request_stop", lambda turn, ttl: stops.append(turn))
	at(api, TIMEOUT + 1)
	row = turn_row()
	code = api._stale_code(row, config())
	assert code == "not_started"
	api._close_stale_turn("ses_1", row.name, code, config())
	assert stops == [row.name]
	doctype, name, values = writes[0]
	assert (doctype, name) == ("Dockethand Chat Turn", row.name)
	assert values["status"] == "Failed"
	assert values["error_code"] == "not_started"
	assert values["error_message"] == api.failure_message("not_started")
	assert values["retryable"] == 1
	assert writes[1] == ("Dockethand Chat Session", "ses_1", "running_turn", None)


def test_stop_pressed_while_a_turn_waited_ends_it_as_stopped_not_busy(api: Any) -> None:
	row = turn_row()
	api.stopped.add(row.name)
	at(api, TIMEOUT)
	assert api._stale_code(row, config()) == "stopped"
	payload = api._turn_payload(row, config())
	assert payload["status"] == "failed"
	assert payload["error"] == {
		"code": "stopped",
		"message": api.failure_message("stopped"),
		"retryable": False,
	}


def test_closing_a_stopped_waiting_turn_stores_it_as_stopped(
	api: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
	writes: list[tuple[Any, ...]] = []
	monkeypatch.setattr(api.frappe.db, "set_value", lambda *args: writes.append(args), raising=False)
	monkeypatch.setattr(api, "request_stop", lambda turn, ttl: None)
	api._close_stale_turn("ses_1", "turn_aaaaaaaaaaaaaaaa", "stopped", config())
	values = writes[0][2]
	assert values["error_code"] == "stopped"
	assert values["error_message"] == api.failure_message("stopped")
	assert values["retryable"] == 0


def test_a_waiting_turn_before_its_deadline_still_blocks_the_session(api: Any) -> None:
	at(api, TIMEOUT - 1)
	assert api._stale_code(turn_row(), config()) is None


# send_message with a waiting turn in the session


SESSION_NAME = "ses_bbbbbbbbbbbbbbbb"
USER = "kiri@example.com"


class SendDb:
	"""The rows send_message reads and writes, by doctype."""

	def __init__(self, waiting: types.SimpleNamespace) -> None:
		self.waiting = waiting
		self.reads: list[tuple[str, Any, dict[str, Any]]] = []
		self.writes: list[tuple[Any, ...]] = []

	def get_value(self, doctype: str, name: Any, fields: Any = None, **kwargs: Any) -> Any:
		self.reads.append((doctype, name, kwargs))
		if doctype == "Dockethand Chat Session":
			return types.SimpleNamespace(
				name=SESSION_NAME,
				user=USER,
				provider="gemini",
				model="m",
				tools_fingerprint="fp",
				turn_count=1,
				running_turn=self.waiting.name,
			)
		if doctype == "Dockethand Chat Turn" and name == self.waiting.name:
			return self.waiting
		return None

	def set_value(self, *args: Any, **kwargs: Any) -> None:
		self.writes.append(args)
		if args[0] == "Dockethand Chat Turn" and isinstance(args[2], dict):
			for key, value in args[2].items():
				setattr(self.waiting, key, value)

	def count(self, doctype: str, filters: Any) -> int:
		return 0


@pytest.fixture
def send(api: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
	fake = api.frappe
	waiting = turn_row()
	db = SendDb(waiting)
	fake.db = db
	fake.session = types.SimpleNamespace(user=USER)
	fake.flags = types.SimpleNamespace(dockethand_store_writes=None)
	inserted: list[dict[str, Any]] = []

	def get_all(doctype: str, **kwargs: Any) -> list[Any]:
		if "client_ref" in kwargs.get("filters", {}):
			return []
		# The session's latest turn: the waiting one, as it now stands.
		return [
			types.SimpleNamespace(
				name=waiting.name,
				status=waiting.status,
				error_code=waiting.error_code,
				retryable=waiting.retryable,
				user_text=waiting.user_text,
				page=None,
			)
		]

	def get_doc(values: dict[str, Any]) -> Any:
		inserted.append(values)
		name = "turn_cccccccccccccccc"
		return types.SimpleNamespace(insert=lambda **kwargs: types.SimpleNamespace(name=name))

	fake.get_all = get_all
	fake.get_doc = get_doc
	monkeypatch.setattr(api, "_require_dockethand_user", lambda: None)
	settings = types.SimpleNamespace(
		enabled=True,
		configured=True,
		provider="gemini",
		model="m",
		messages_per_hour=30,
		limits=types.SimpleNamespace(turn_timeout_seconds=TIMEOUT, max_session_turns=40),
	)
	monkeypatch.setattr(api, "load_config", lambda: settings)
	monkeypatch.setattr(api, "get_registry", lambda: types.SimpleNamespace(fingerprint=lambda: "fp"))
	stops: list[str] = []
	monkeypatch.setattr(api, "request_stop", lambda turn, ttl: stops.append(turn))
	queued: list[dict[str, Any]] = []
	monkeypatch.setattr(api, "enqueue_turn", lambda **kwargs: queued.append(kwargs))
	return types.SimpleNamespace(db=db, waiting=waiting, inserted=inserted, queued=queued, stops=stops)


def test_a_send_after_a_waiting_turns_deadline_closes_it_as_never_started(api: Any, send: Any) -> None:
	at(api, TIMEOUT + 1)
	answer = api.send_message(client_ref="fm-probe-1", text="And now?", session=SESSION_NAME)
	assert answer["ok"] is True
	assert answer["turn"] == "turn_cccccccccccccccc"
	# The waiting turn was read under its row lock, then closed as never started.
	turn_reads = [kwargs for doctype, _, kwargs in send.db.reads if doctype == "Dockethand Chat Turn"]
	assert turn_reads[0].get("for_update") is True
	assert send.waiting.status == "Failed"
	assert send.waiting.error_code == "not_started"
	assert send.waiting.error_message == api.failure_message("not_started")
	assert send.stops == [send.waiting.name]
	# The new turn goes ahead, and its context says the one before never started.
	assert send.queued[0]["previous_turn"] == "not_started"
	assert send.inserted[0]["user_text"] == "And now?"


def test_a_send_before_a_waiting_turns_deadline_is_busy(api: Any, send: Any) -> None:
	at(api, TIMEOUT - 1)
	answer = api.send_message(client_ref="fm-probe-2", text="And now?", session=SESSION_NAME)
	assert answer["ok"] is False
	assert answer["error"]["code"] == "busy"
	assert send.waiting.status == "Running"
	assert send.queued == []


def test_a_turn_a_worker_picked_up_is_not_closed_at_the_deadline(api: Any, send: Any) -> None:
	send.waiting.job_started_at = NOW + timedelta(seconds=TIMEOUT - 1)
	at(api, TIMEOUT + 1)
	answer = api.send_message(client_ref="fm-probe-3", text="And now?", session=SESSION_NAME)
	assert answer["error"]["code"] == "busy"
	assert send.waiting.status == "Running"
