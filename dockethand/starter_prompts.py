"""Suggested first questions for an empty panel (docs/contracts.md section 5, `get_starter_prompts`).

Role prompts follow the job the user's ERPNext roles describe; page prompts follow the record type
open on their page. Each is a question Dockethand's tools can answer, or a request it can prepare for the
user's sign-off.

The demo site (`dockethand.boot.is_demo_site`) gets the prompts its replay script and rehearsal are
built around, which name its items, customers and suppliers. Any other site gets generic ones that
name no record, so they make sense on a site with little data in it.
"""

from collections.abc import Callable, Iterable

from dockethand.translate import _

MAX_ROLE_PROMPTS = 3
MAX_PAGE_PROMPTS = 2

Prompts = Callable[[], list[str]]
RoleTable = tuple[tuple[frozenset[str], Prompts], ...]


# The demo site


def _director() -> list[str]:
	return [
		_("Which projects are over budget or running late?"),
		_("Who owes us money more than 30 days overdue?"),
		_("Quote Coastal Developments for 12 PF-18 frames plus delivery, valid 30 days."),
	]


def _project_manager() -> list[str]:
	return [
		_("Which projects are over budget or running late?"),
		_("Can we build 20 PF-18 portal frames this week? What are we short of?"),
		_("Quote Coastal Developments for 12 PF-18 frames plus delivery, valid 30 days."),
	]


def _purchasing() -> list[str]:
	return [
		_("What do we need to reorder?"),
		_("Have bolt prices from Pacific Fasteners gone up?"),
		_("Order 2,000 M20 bolts from our usual supplier at the last price."),
	]


def _shop_floor() -> list[str]:
	return [
		_("How much 310UB40 do we have and where?"),
		_("Can we build 20 PF-18 portal frames this week? What are we short of?"),
		_("Which purchase orders are late?"),
	]


def _anyone() -> list[str]:
	return [
		_("How much 310UB40 do we have and where?"),
		_("What is arriving this week?"),
		_("Which work orders are in progress?"),
	]


# First match wins, so the broadest job comes first.
_DEMO_BY_ROLE: RoleTable = (
	(frozenset({"System Manager", "Accounts Manager"}), _director),
	(frozenset({"Projects Manager"}), _project_manager),
	(frozenset({"Purchase Manager", "Purchase User"}), _purchasing),
	(frozenset({"Manufacturing User", "Manufacturing Manager", "Stock User"}), _shop_floor),
)


# Any other site


def _manager() -> list[str]:
	return [
		_("Which projects are over budget or running late?"),
		_("Who owes us money more than 30 days overdue?"),
		_("What do we owe our suppliers?"),
	]


def _projects() -> list[str]:
	return [
		_("Which projects are over budget or running late?"),
		_("Which open tasks are overdue?"),
		_("Which projects are due to finish this month?"),
	]


def _accounts() -> list[str]:
	return [
		_("Who owes us money more than 30 days overdue?"),
		_("What do we owe our suppliers?"),
		_("Which sales invoices are still unpaid?"),
	]


def _buying() -> list[str]:
	return [
		_("What do we need to reorder?"),
		_("Which purchase orders are late?"),
		_("What is arriving this week?"),
	]


def _selling() -> list[str]:
	return [
		_("Which sales orders are still to be delivered?"),
		_("Which quotations are still open?"),
		_("Which sales orders are late for delivery?"),
	]


def _manufacturing() -> list[str]:
	return [
		_("Which work orders are in progress?"),
		_("What do we need to reorder?"),
		_("Which purchase orders are late?"),
	]


def _stock() -> list[str]:
	return [
		_("What do we need to reorder?"),
		_("What is arriving this week?"),
		_("Which purchase orders are late?"),
	]


def _generic_anyone() -> list[str]:
	return [
		_("What is arriving this week?"),
		_("Which work orders are in progress?"),
		_("What do we need to reorder?"),
	]


# ERPNext's own roles. First match wins, so the broadest job comes first.
_GENERIC_BY_ROLE: RoleTable = (
	(frozenset({"System Manager", "Accounts Manager"}), _manager),
	(frozenset({"Projects Manager", "Projects User"}), _projects),
	(frozenset({"Accounts User"}), _accounts),
	(frozenset({"Purchase Manager", "Purchase User"}), _buying),
	(frozenset({"Sales Manager", "Sales User"}), _selling),
	(frozenset({"Manufacturing Manager", "Manufacturing User"}), _manufacturing),
	(frozenset({"Stock Manager", "Stock User"}), _stock),
)


def _item() -> list[str]:
	return [
		_("How much of this item do we have and where?"),
		_("Have purchase prices for this item gone up?"),
	]


def _project() -> list[str]:
	return [
		_("How is this project tracking against its budget?"),
		_("Which tasks on this project are overdue?"),
	]


def _sales_invoice() -> list[str]:
	return [_("Has this invoice been paid?"), _("What else does this customer owe us?")]


def _work_order() -> list[str]:
	return [
		_("Do we have the materials for this work order?"),
		_("What is holding this work order up?"),
	]


# On the demo site a Batch of a section is one heat of steel (dockethand.demo.data.heats).
def _heat() -> list[str]:
	return [_("Where did this heat go?"), _("Which mill certificate covers this heat?")]


def _batch() -> list[str]:
	return [_("Where did this batch go?"), _("Which work orders used this batch?")]


_BY_PAGE: dict[str, Prompts] = {
	"Item": _item,
	"Project": _project,
	"Sales Invoice": _sales_invoice,
	"Work Order": _work_order,
}


def _pages(demo: bool) -> dict[str, Prompts]:
	return {**_BY_PAGE, "Batch": _heat if demo else _batch}


def role_prompts(roles: Iterable[str], *, demo: bool) -> list[str]:
	held = set(roles)
	table, fallback = (_DEMO_BY_ROLE, _anyone) if demo else (_GENERIC_BY_ROLE, _generic_anyone)
	for wanted, prompts in table:
		if held & wanted:
			return prompts()[:MAX_ROLE_PROMPTS]
	return fallback()[:MAX_ROLE_PROMPTS]


def page_prompts(doctype: str | None, view: str | None = "form", *, demo: bool) -> list[str]:
	"""Prompts about the record open on the page. Only a form names one record."""
	pages = _pages(demo)
	if view != "form" or not doctype or doctype not in pages:
		return []
	return pages[doctype]()[:MAX_PAGE_PROMPTS]


def select_prompts(roles: Iterable[str], page: dict | None = None, *, demo: bool) -> list[dict[str, str]]:
	"""Page prompts first, as they are about what the user is looking at, then role prompts."""
	page = page or {}
	chosen = [
		{"text": text, "kind": "page"}
		for text in page_prompts(page.get("doctype"), page.get("view"), demo=demo)
	]
	seen = {prompt["text"] for prompt in chosen}
	chosen += [{"text": text, "kind": "role"} for text in role_prompts(roles, demo=demo) if text not in seen]
	return chosen
