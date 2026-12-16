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


def test_a_waiting_turn_before_its_deadline_still_blocks_the_session(api: Any) -> None:
	at(api, TIMEOUT - 1)
	assert api._stale_code(turn_row(), config()) is None
