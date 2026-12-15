"""Which queue a turn goes to: its own `dockethand` queue where the bench declares one, `long` where it
does not, with the turn's own timeout either way."""

import contextlib
import importlib
import sys
import types
from typing import Any

import pytest

from tests.test_writes_stubbed import stub  # noqa: F401  (pytest fixture)

STANDARD_QUEUES = {"short": 300, "default": 300, "long": 1500}
DEMO_QUEUES = STANDARD_QUEUES | {"dockethand": 300}
TURN_TIMEOUT = 240


@pytest.fixture
def bench(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> types.SimpleNamespace:  # noqa: F811
	"""The stand-in `frappe` with Frappe's queue list and a record of every enqueue."""
	state = types.SimpleNamespace(queues=dict(STANDARD_QUEUES), enqueued=[])
	background_jobs = types.ModuleType("frappe.utils.background_jobs")
	background_jobs.get_queues_timeout = lambda: state.queues
	monkeypatch.setitem(sys.modules, "frappe.utils.background_jobs", background_jobs)
	stub.enqueue = lambda method, **kwargs: state.enqueued.append((method, kwargs))
	state.frappe = stub
	return state


def test_a_bench_that_declares_the_queue_keeps_it(bench: types.SimpleNamespace) -> None:
	bench.queues = dict(DEMO_QUEUES)
	queues = importlib.import_module("dockethand.queues")
	assert queues.turn_queue() == "dockethand"


def test_a_standard_bench_falls_back_to_long(bench: types.SimpleNamespace) -> None:
	queues = importlib.import_module("dockethand.queues")
	assert queues.turn_queue() == "long"
	# The fallback must be a queue Frappe accepts on every bench.
	assert queues.turn_queue() in STANDARD_QUEUES


@pytest.mark.parametrize(("declared", "expected"), [(DEMO_QUEUES, "dockethand"), (STANDARD_QUEUES, "long")])
def test_the_turn_keeps_its_own_timeout_on_either_queue(
	bench: types.SimpleNamespace, declared: dict[str, int], expected: str
) -> None:
	bench.queues = dict(declared)
	queues = importlib.import_module("dockethand.queues")
	queues.enqueue_turn(timeout=285, session="ses_a", turn="turn_a")
	[(method, kwargs)] = bench.enqueued
	assert method == "dockethand.jobs.run_turn_job"
	assert kwargs["queue"] == expected
	# Not the queue's own timeout (1500 for long, 300 for dockethand).
	assert kwargs["timeout"] == 285
	assert kwargs["enqueue_after_commit"] is True
	assert kwargs["session"] == "ses_a"
	assert kwargs["turn"] == "turn_a"


@pytest.mark.parametrize(("declared", "at_front"), [(DEMO_QUEUES, False), (STANDARD_QUEUES, True)])
def test_only_a_turn_on_the_shared_long_queue_jumps_the_backlog(
	bench: types.SimpleNamespace, declared: dict[str, int], at_front: bool
) -> None:
	bench.queues = dict(declared)
	queues = importlib.import_module("dockethand.queues")
	queues.enqueue_turn(timeout=285, session="ses_a", turn="turn_a")
	[(_, kwargs)] = bench.enqueued
	assert kwargs["at_front"] is at_front


@pytest.mark.parametrize(("declared", "expected"), [(DEMO_QUEUES, "dockethand"), (STANDARD_QUEUES, "long")])
def test_send_message_queues_the_turn_with_its_timeout_plus_grace(
	bench: types.SimpleNamespace, monkeypatch: pytest.MonkeyPatch, declared: dict[str, int], expected: str
) -> None:
	bench.queues = dict(declared)
	fake = bench.frappe
	fake.session = types.SimpleNamespace(user="kiri@example.com")
	fake.db = types.SimpleNamespace(set_value=lambda *args, **kwargs: None)
	names = iter(["ses_new", "turn_new"])

	def get_doc(values: dict[str, Any]) -> Any:
		inserted = types.SimpleNamespace(name=next(names))
		return types.SimpleNamespace(insert=lambda **kwargs: inserted)

	fake.get_doc = get_doc
	api = importlib.import_module("dockethand.api")
	config = types.SimpleNamespace(
		enabled=True,
		configured=True,
		provider="gemini",
		model="m",
		messages_per_hour=30,
		limits=types.SimpleNamespace(turn_timeout_seconds=TURN_TIMEOUT, max_session_turns=40),
	)
	monkeypatch.setattr(api, "_require_dockethand_user", lambda: None)
	monkeypatch.setattr(api, "_replayed", lambda user, client_ref: None)
	monkeypatch.setattr(api, "_messages_in_last_hour", lambda user: 0)
	monkeypatch.setattr(api, "load_config", lambda: config)
	monkeypatch.setattr(api, "get_registry", lambda: types.SimpleNamespace(fingerprint=lambda: "fp"))
	monkeypatch.setattr(api, "user_context", lambda user: None)
	monkeypatch.setattr(api, "system_prompt", lambda context: "prompt")
	monkeypatch.setattr(api, "store_writes", contextlib.nullcontext)

	answer = api.send_message(client_ref="ref_1", text="How is the Harbour project going?")

	assert answer == {"ok": True, "session": "ses_new", "turn": "turn_new"}
	[(method, kwargs)] = bench.enqueued
	assert method == "dockethand.jobs.run_turn_job"
	assert kwargs["queue"] == expected
	assert kwargs["timeout"] == TURN_TIMEOUT + api.JOB_GRACE_SECONDS
	assert kwargs["enqueue_after_commit"] is True
	assert (kwargs["session"], kwargs["turn"]) == ("ses_new", "turn_new")
