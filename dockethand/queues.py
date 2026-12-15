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
	"""Queue a turn's job once the current transaction commits, with the turn's own timeout on either
	queue.

	The turn's deadline runs from when the message was accepted, so time spent waiting in the queue
	counts against it: a turn that waits longer than its timeout fails as timed out without calling
	the model, and the panel may first show it as failed at its timeout plus 60 seconds. A bench that
	wants turns never to wait behind ERPNext's jobs declares the `dockethand` queue and runs a worker
	for it.
	"""
	queue = turn_queue()
	frappe.enqueue(
		"dockethand.jobs.run_turn_job",
		queue=queue,
		timeout=timeout,
		# The job must not start before this request's transaction is committed.
		enqueue_after_commit=True,
		# Someone is waiting for this answer: on the shared long queue it goes ahead of ERPNext's
		# backlog of long jobs rather than behind it. On its own queue, turns keep their order.
		at_front=queue == FALLBACK_QUEUE,
		**kwargs,
	)
