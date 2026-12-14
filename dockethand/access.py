"""Who may use Dockethand and who may see its records (docs/contracts.md sections 5 and 7)."""

from collections.abc import Iterator
from contextlib import contextmanager

import frappe

DOCKETHAND_USER_ROLE = "Dockethand User"
ADMIN_ROLE = "System Manager"

# Rows of these doctypes belong to the user in their `user` field. Chat messages are not listed:
# only a System Manager may read them, which the doctype's own permissions already say.
OWNED_DOCTYPES = (
	"Dockethand Chat Session",
	"Dockethand Chat Turn",
	"Dockethand Action",
	"Dockethand Tool Log",
)
# Written only by Dockethand's own code (section 7).
LOG_DOCTYPES = (*OWNED_DOCTYPES, "Dockethand Chat Message")


def can_use_dockethand(user: str | None = None) -> bool:
	"""Only the Dockethand User role grants use. Administrator holds every role, so it passes too."""
	user = user or frappe.session.user
	if user == "Guest":
		return False
	return DOCKETHAND_USER_ROLE in frappe.get_roles(user)


def sees_every_user(user: str) -> bool:
	return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def has_permission(doc, ptype: str | None = None, user: str | None = None, debug: bool = False) -> bool:
	"""`has_permission` hook: a Dockethand User reaches only rows whose `user` is them.

	Frappe asks this only after the role permissions allowed the request, so it can only narrow them.
	"""
	user = user or frappe.session.user
	return sees_every_user(user) or doc.get("user") == user


def permission_query_conditions(user: str | None = None, doctype: str | None = None):
	"""`permission_query_conditions` hook: the same rule for list views, reports and `get_list`.

	Frappe 16 accepts a query builder term here on both of its query engines, so no SQL is written.
	"""
	user = user or frappe.session.user
	if sees_every_user(user) or not doctype:
		return None
	return frappe.qb.DocType(doctype).user == user


@contextmanager
def store_writes() -> Iterator[None]:
	"""Mark the code inside as Dockethand's own, the only writer of its log doctypes."""
	previous = frappe.flags.dockethand_store_writes
	frappe.flags.dockethand_store_writes = True
	try:
		yield
	finally:
		frappe.flags.dockethand_store_writes = previous


def guard_log_write(doc) -> None:
	"""Refuse any write to a log doctype that does not come from Dockethand's own code.

	Role permissions already deny create, write and delete; this also holds for Administrator,
	who bypasses role permissions, so the audit trail cannot be edited through Desk or REST.
	"""
	if not frappe.flags.dockethand_store_writes:
		frappe.throw(
			frappe._("{0} records are written by Dockethand only.").format(frappe._(doc.doctype)),
			frappe.PermissionError,
		)
