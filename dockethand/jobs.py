"""Background jobs. A turn runs here, on a worker, as the user who sent the message."""

import traceback
from datetime import datetime

import frappe

from dockethand.access import store_writes
from dockethand.agent.events import TurnEvents
from dockethand.agent.llm import Usage
from dockethand.agent.loop import INTERNAL, TurnResult, run_turn
from dockethand.agent.tooling import PageContext
from dockethand.clients import build_client
from dockethand.codec import loads
from dockethand.context import user_context
from dockethand.failures import failure_message
from dockethand.realtime import CACHE_GRACE_SECONDS, Emitter, TurnLive
from dockethand.settings import load_config, setup_fingerprint
from dockethand.store import SESSION, TURN, FrappeStore
from dockethand.times import from_db, to_db, utcnow
from dockethand.tools.registry import get_registry


def _page(data: object) -> PageContext | None:
	if not isinstance(data, dict):
		return None
	return PageContext(
		view=data.get("view") or "other",
		doctype=data.get("doctype"),
		docname=data.get("docname"),
		route=data.get("route") or "",
	)


def run_turn_job(
	*,
	session: str,
	turn: str,
	previous_turn: str | None = None,
	provider: str | None = None,
	model: str | None = None,
) -> None:
	"""Run one accepted turn with the provider and model `send_message` accepted it for. A job the
	queue delivers late, for a turn that is no longer the session's running turn, exits without calling
	the model (docs/contracts.md section 5.1)."""
	row = frappe.db.get_value(
		TURN, turn, ["status", "user", "user_text", "page", "client_ref", "started_at"], as_dict=True
	)
	session_row = frappe.db.get_value(
		SESSION, session, ["running_turn", "provider", "model", "system_prompt"], as_dict=True
	)
	if not row or not session_row or row.status != "Running" or session_row.running_turn != turn:
		return
	if not _record_job_start(turn):
		return

	config = load_config()
	live = TurnLive(
		session=session,
		turn=turn,
		user=row.user,
		ttl=config.limits.turn_timeout_seconds + CACHE_GRACE_SECONDS,
	)
	provider = provider or session_row.provider
	model = model or session_row.model
	store = FrappeStore(live)
	emit = Emitter(live)
	try:
		store.fingerprint = setup_fingerprint(provider, model, config.base_url, config.api_key)
		context = user_context(row.user)
		llm = build_client(provider, model, config)
		registry = get_registry()
	except Exception:
		# Nothing has been sent yet: end the turn here so the panel is not left waiting.
		_fail_before_start(store, emit, turn, session, traceback.format_exc())
		return

	run_turn(
		session_id=session,
		turn_id=turn,
		user=context,
		system=session_row.system_prompt,
		user_text=row.user_text,
		page=_page(loads(row.page)),
		llm=llm,
		registry=registry,
		store=store,
		emit=emit,
		limits=config.limits,
		clock=utcnow,
		client_ref=row.client_ref or "",
		started_at=from_db(row.started_at),
		previous_turn=previous_turn,
	)


def _record_job_start(turn: str) -> bool:
	"""Mark the turn as picked up by a worker, so the panel stops saying it waits for one. Returns
	False, writing nothing, when the turn is no longer running: the job must then not start it.

	Decided under the turn's row lock, which `send_message` also takes before it closes a waiting
	turn, so the two cannot both win: either the close comes first and is seen here, or the start is
	committed first and `send_message` sees it. Committed at once: `get_session` reads it from another
	process while this job runs. Recorded on the turn rather than read from RQ, because RQ forgets a
	job soon after it ends and knows nothing of a job lost with its queue (docs/contracts.md section
	5.1).
	"""
	status = frappe.db.get_value(TURN, turn, "status", for_update=True)
	if status != "Running":
		# Ends the transaction, releasing the lock.
		frappe.db.commit()
		return False
	with store_writes():
		frappe.db.set_value(TURN, turn, "job_started_at", to_db(utcnow()), update_modified=False)
	frappe.db.commit()
	return True


def _fail_before_start(store: FrappeStore, emit: Emitter, turn: str, session: str, detail: str) -> None:
	store.log_error(f"Dockethand turn {turn} could not start", detail)
	ended: datetime = utcnow()
	result = TurnResult(
		status="failed",
		text="",
		refs=(),
		error_code=INTERNAL,
		retryable=True,
		usage=Usage(),
		ended_at=ended,
	)
	if store.finish_turn(turn, result):
		emit(
			TurnEvents(session, turn).turn_failed(
				code=INTERNAL, message=failure_message(INTERNAL), retryable=True, text="", ended_at=ended
			)
		)
