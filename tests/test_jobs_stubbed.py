"""`run_turn_job` against a stand-in `frappe`: it records that a worker picked the turn up, committed,
before the loop runs, and only for a turn that is still the session's running turn (#105)."""

import importlib
import sys
import types
from collections.abc import Iterator
from typing import Any

import pytest

from tests.test_writes_stubbed import stub  # noqa: F401  (pytest fixture)

TURN = "turn_aaaaaaaaaaaaaaaa"
SESSION = "ses_bbbbbbbbbbbbbbbb"


class JobDb:
	def __init__(
		self, log: list[Any], status: str, running_turn: str, locked_status: str | None = None
	) -> None:
		self.log = log
		self.status = status
		self.running_turn = running_turn
		# The status the locking read finds, when the turn was closed after the first read.
		self.locked_status = locked_status or status

	def get_value(self, doctype: str, name: Any, fields: Any = None, **kwargs: Any) -> Any:
		if kwargs.get("for_update"):
			self.log.append(("locked_read", doctype, name, fields))
			return self.locked_status
		if doctype == "Dockethand Chat Turn":
			return types.SimpleNamespace(
				status=self.status,
				user="kiri@example.com",
				user_text="How many M20 bolts?",
				page=None,
				client_ref="fm-1",
				started_at=None,
			)
		return types.SimpleNamespace(
			running_turn=self.running_turn, provider="gemini", model="m", system_prompt="You are Dockethand."
		)

	def set_value(self, *args: Any, **kwargs: Any) -> None:
		self.log.append(("set_value", args, kwargs))

	def commit(self) -> None:
		self.log.append(("commit",))


@pytest.fixture
def jobs(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:  # noqa: F811
	for name in ("dockethand.jobs", "dockethand.clients"):
		monkeypatch.delitem(sys.modules, name, raising=False)
	stub.flags = types.SimpleNamespace(dockethand_store_writes=None)
	module = importlib.import_module("dockethand.jobs")
	module.log = []
	config = types.SimpleNamespace(
		limits=types.SimpleNamespace(turn_timeout_seconds=90), base_url="", api_key="secret"
	)
	module.store = types.SimpleNamespace(fingerprint="")
	monkeypatch.setattr(module, "load_config", lambda: config)
	monkeypatch.setattr(module, "TurnLive", lambda **kwargs: types.SimpleNamespace(**kwargs))
	monkeypatch.setattr(module, "FrappeStore", lambda live: module.store)
	monkeypatch.setattr(module, "setup_fingerprint", lambda *args: "|".join(args))
	monkeypatch.setattr(module, "Emitter", lambda live: "emit")
	monkeypatch.setattr(module, "user_context", lambda user: "context")
	monkeypatch.setattr(module, "build_client", lambda *args: "llm")
	monkeypatch.setattr(module, "get_registry", lambda: "registry")
	monkeypatch.setattr(module, "run_turn", lambda **kwargs: module.log.append(("run_turn",)))
	yield module
	for name in ("dockethand.jobs", "dockethand.clients"):
		sys.modules.pop(name, None)


def test_the_start_is_recorded_and_committed_before_the_loop_runs(jobs: Any) -> None:
	jobs.frappe.db = JobDb(jobs.log, "Running", TURN)
	jobs.run_turn_job(session=SESSION, turn=TURN)
	assert [entry[0] for entry in jobs.log] == ["locked_read", "set_value", "commit", "run_turn"]
	# The status is read under the turn's row lock, which send_message takes too.
	assert jobs.log[0][1:] == ("Dockethand Chat Turn", TURN, "status")
	_, args, kwargs = jobs.log[1]
	assert args[:3] == ("Dockethand Chat Turn", TURN, "job_started_at")
	assert kwargs == {"update_modified": False}


def test_the_store_keeps_the_fingerprint_of_the_settings_the_turn_runs_with(jobs: Any) -> None:
	jobs.frappe.db = JobDb(jobs.log, "Running", TURN)
	jobs.run_turn_job(session=SESSION, turn=TURN, provider="anthropic", model="claude-x")
	assert jobs.store.fingerprint == "anthropic|claude-x||secret"
	jobs.store.fingerprint = ""
	jobs.run_turn_job(session=SESSION, turn=TURN)
	# Without a provider and model from send_message, the session's pinned ones.
	assert jobs.store.fingerprint == "gemini|m||secret"


def test_a_turn_closed_after_the_first_read_is_not_started(jobs: Any) -> None:
	"""send_message closed it between the job's first read and its locking read: nothing is written,
	the lock is released, and the loop never runs."""
	jobs.frappe.db = JobDb(jobs.log, "Running", TURN, locked_status="Failed")
	jobs.run_turn_job(session=SESSION, turn=TURN)
	assert [entry[0] for entry in jobs.log] == ["locked_read", "commit"]


@pytest.mark.parametrize(
	("status", "running_turn"), [("Failed", TURN), ("Running", "turn_cccccccccccccccc"), ("Running", None)]
)
def test_a_turn_that_is_no_longer_running_records_nothing(jobs: Any, status: str, running_turn: Any) -> None:
	jobs.frappe.db = JobDb(jobs.log, status, running_turn)
	jobs.run_turn_job(session=SESSION, turn=TURN)
	assert jobs.log == []
