"""The RQ queue a turn runs on.

Turns prefer their own queue, `dockethand`, so an answer never waits behind ERPNext's long jobs. A
bench only has that queue when its common site config declares it under `workers`; a standard bench
has only `short`, `default` and `long`, and `frappe.enqueue` refuses any other name. There a turn
goes to `long`, which every bench serves.
"""

from typing import Any

import frappe

TURN_QUEUE = "dockethand"
FALLBACK_QUEUE = "long"


def turn_queue() -> str:
	"""`dockethand` if this bench declares it, else `long`.

	Decided from the same list `frappe.enqueue` validates a queue name against, so a turn is never
	sent to a queue Frappe would refuse. Frappe caches that list for the life of the process: a change
	to `workers` takes effect when the web and worker processes restart.
	"""
	# Imported here so the unit tests' stand-in `frappe` needs this module only where it is used.
	from frappe.utils.background_jobs import get_queues_timeout

	return TURN_QUEUE if TURN_QUEUE in get_queues_timeout() else FALLBACK_QUEUE


def enqueue_turn(*, timeout: int, **kwargs: Any) -> None:
	"""Queue a turn's job once the current transaction commits.

	The timeout is the turn's own, whichever queue takes the job, so the job still ends before the
	turn could be called dead.
	"""
	frappe.enqueue(
		"dockethand.jobs.run_turn_job",
		queue=turn_queue(),
		timeout=timeout,
		# The job must not start before this request's transaction is committed.
		enqueue_after_commit=True,
		**kwargs,
	)
