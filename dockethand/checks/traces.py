"""What a rolled-back run would still leave behind outside the database, and its removal.

Frappe queues a document's global search text in Redis (`global_search_queue`) as soon as the
document is saved, not when the transaction commits; the scheduler's `sync_global_search` later
writes the queue into the `__global_search` table. Without this clean-up every user, order or
session the checks create and roll back would be indexed for search afterwards, under its name.
"""

import json
from collections import Counter

import frappe
from frappe.utils.global_search import update_global_search

SEARCH_QUEUE = "global_search_queue"


def search_queue() -> Counter:
	"""The queued search updates, as raw entries with their counts."""
	return Counter(frappe.cache.lrange(SEARCH_QUEUE, 0, -1))


def drop_search_updates(before: Counter) -> int:
	"""Remove the search updates queued since `before`, after the rollback, and queue the committed
	text again for any of those documents that still exist (one edited and rolled back, or one a
	person saved while the checks ran), so the index ends up as the committed data says."""
	added = search_queue() - before
	key = frappe.cache.make_key(SEARCH_QUEUE)
	still_there = set()
	for value, count in added.items():
		frappe.cache.lrem(key, count, value)
		entry = json.loads(value)
		if frappe.db.exists(entry["doctype"], entry["name"]):
			still_there.add((entry["doctype"], entry["name"]))
	for doctype, name in sorted(still_there):
		update_global_search(frappe.get_doc(doctype, name))
	return sum(added.values())
