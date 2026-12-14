"""Suggested first questions for an empty panel (docs/contracts.md section 5, `get_starter_prompts`).

Role prompts follow the job the user's ERPNext roles describe; page prompts follow the record type
open on their page. Each is a question Dockethand's tools can answer, or a request it can prepare for the
user's sign-off.

The demo site (`dockethand.boot.is_demo_site`) gets the prompts its replay script and rehearsal are
built around, which name its items, customers and suppliers; its roles are seeded to fit them, so they
are offered as they are. Any other site gets generic prompts that name no record. Each declares what
answering it needs, and only those the user can have answered are offered: the caller passes the
check in, so this module stays free of Frappe.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from dockethand.translate import _

MAX_ROLE_PROMPTS = 3
MAX_PAGE_PROMPTS = 2


@dataclass(frozen=True)
class Needs:
	"""What a tool needs to answer a prompt: record types the user must read and Dockethand's settings
	must allow (the tool's own `require`), and reports it runs through `run_report`."""

	doctypes: tuple[str, ...] = ()
	reports: tuple[str, ...] = ()


# Whether the signed-in user can have a prompt with these needs answered.
Answerable = Callable[[Needs], bool]
Offer = tuple[str, Needs]
Prompts = Callable[[], list[str]]
Offers = Callable[[], list[Offer]]
RoleTable = tuple[tuple[frozenset[str], Prompts], ...]
OfferTable = tuple[tuple[frozenset[str], Offers], ...]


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


# Any other site. Each prompt names the tool that answers it and what that tool requires.

PROJECT = Needs(("Project",))  # get_project_health, or list_records on Project
TASK = Needs(("Task",))  # list_records on Task
SALES_INVOICE = Needs(("Sales Invoice",))  # get_overdue_receivables, or list_records
PAYABLE = Needs(reports=("Accounts Payable",))  # run_report
PURCHASE_ORDER = Needs(("Purchase Order",))  # get_purchase_orders_due
MATERIAL_REQUEST = Needs(("Material Request",))  # list_records
REORDER = Needs(("Item", "Bin"))  # get_reorder_status
PURCHASE_RECEIPT = Needs(("Purchase Receipt",))  # list_records
SALES_ORDER = Needs(("Sales Order",))  # list_records
QUOTATION = Needs(("Quotation",))  # list_records
WORK_ORDER = Needs(("Work Order",))  # list_records


def _manager() -> list[Offer]:
	return [
		(_("Which projects are over budget or running late?"), PROJECT),
		(_("Who owes us money more than 30 days overdue?"), SALES_INVOICE),
		(_("What do we owe our suppliers?"), PAYABLE),
	]


def _projects() -> list[Offer]:
	return [
		(_("Which projects are over budget or running late?"), PROJECT),
		(_("Which projects are due to finish this month?"), PROJECT),
		(_("How did our completed projects go against budget?"), PROJECT),
	]


def _accounts() -> list[Offer]:
	return [
		(_("Who owes us money more than 30 days overdue?"), SALES_INVOICE),
		(_("What do we owe our suppliers?"), PAYABLE),
		(_("Which sales invoices are still unpaid?"), SALES_INVOICE),
	]


def _buying() -> list[Offer]:
	return [
		(_("Which purchase orders are late?"), PURCHASE_ORDER),
		(_("What is arriving this week?"), PURCHASE_ORDER),
		(_("Which material requests are still open?"), MATERIAL_REQUEST),
	]


def _selling() -> list[Offer]:
	return [
		(_("Which sales orders are still to be delivered?"), SALES_ORDER),
		(_("Which quotations are still open?"), QUOTATION),
		(_("Which sales orders are late for delivery?"), SALES_ORDER),
	]


def _manufacturing() -> list[Offer]:
	return [
		(_("Which work orders are in progress?"), WORK_ORDER),
		(_("Which work orders are late?"), WORK_ORDER),
		(_("Which work orders have not started?"), WORK_ORDER),
	]


def _stock() -> list[Offer]:
	return [
		(_("What do we need to reorder?"), REORDER),
		(_("What have we received this week?"), PURCHASE_RECEIPT),
		(_("Which material requests are still open?"), MATERIAL_REQUEST),
	]


# ERPNext's own roles. The user's group is the first that includes one of their roles, so the broadest
# job comes first. A user in no group, or whose group's prompts they cannot have answered, is topped up
# from the other groups in this order.
_GENERIC_BY_ROLE: OfferTable = (
	(frozenset({"System Manager"}), _manager),
	(frozenset({"Projects Manager", "Projects User"}), _projects),
	(frozenset({"Accounts Manager", "Accounts User"}), _accounts),
	(frozenset({"Purchase Manager", "Purchase User"}), _buying),
	(frozenset({"Sales Manager", "Sales User"}), _selling),
	(frozenset({"Manufacturing Manager", "Manufacturing User"}), _manufacturing),
	(frozenset({"Stock Manager", "Stock User"}), _stock),
)


def _item() -> list[Offer]:
	return [
		(_("How much of this item do we have and where?"), Needs(("Item", "Bin"))),  # get_stock_levels
		(_("Have purchase prices for this item gone up?"), Needs(("Purchase Order", "Item"))),
	]


def _project() -> list[Offer]:
	return [
		(_("How is this project tracking against its budget?"), PROJECT),
		# get_project_health leaves tasks out when Task cannot be read.
		(_("Which tasks on this project are overdue?"), Needs(("Project", "Task"))),
	]


def _sales_invoice() -> list[Offer]:
	return [
		(_("Has this invoice been paid?"), SALES_INVOICE),
		(_("What else does this customer owe us?"), Needs(("Sales Invoice", "Customer"))),
	]


def _work_order() -> list[Offer]:
	return [
		(_("Do we have the materials for this work order?"), Needs(("Work Order", "BOM", "Item", "Bin"))),
		(_("What is holding this work order up?"), WORK_ORDER),
	]


# On the demo site a Batch of a section is one heat of steel (dockethand.demo.data.heats).
def _heat() -> list[str]:
	return [_("Where did this heat go?"), _("Which mill certificate covers this heat?")]


def _batch() -> list[Offer]:
	trace = Needs(("Batch", "Serial and Batch Bundle", "Stock Entry"))  # trace_heat
	return [(_("Where did this batch go?"), trace), (_("Which work orders used this batch?"), trace)]


_BY_PAGE: dict[str, Offers] = {
	"Batch": _batch,
	"Item": _item,
	"Project": _project,
	"Sales Invoice": _sales_invoice,
	"Work Order": _work_order,
}


def _texts(offers: Offers) -> Prompts:
	return lambda: [text for text, _needs in offers()]


_DEMO_BY_PAGE: dict[str, Prompts] = {
	**{doctype: _texts(offers) for doctype, offers in _BY_PAGE.items()},
	"Batch": _heat,
}


def _remembered(can_answer: Answerable) -> Answerable:
	"""The check asked once for each set of needs: several prompts share one."""
	known: dict[Needs, bool] = {}

	def check(needs: Needs) -> bool:
		if needs not in known:
			known[needs] = bool(can_answer(needs))
		return known[needs]

	return check


def _generic_role_prompts(roles: Iterable[str], can_answer: Answerable) -> list[str]:
	held = set(roles)
	own = [index for index, (wanted, _offers) in enumerate(_GENERIC_BY_ROLE) if held & wanted][:1]
	order = own + [index for index in range(len(_GENERIC_BY_ROLE)) if index not in own]
	check = _remembered(can_answer)
	chosen: list[str] = []
	for index in order:
		for text, needs in _GENERIC_BY_ROLE[index][1]():
			if text not in chosen and check(needs):
				chosen.append(text)
				if len(chosen) == MAX_ROLE_PROMPTS:
					return chosen
	return chosen


def role_prompts(roles: Iterable[str], *, demo: bool, can_answer: Answerable) -> list[str]:
	"""Three prompts for the user's job. Off the demo site, only those `can_answer` passes: the user's
	group's first, then the other groups' in table order; none when nothing passes."""
	if not demo:
		return _generic_role_prompts(roles, can_answer)
	held = set(roles)
	for wanted, prompts in _DEMO_BY_ROLE:
		if held & wanted:
			return prompts()[:MAX_ROLE_PROMPTS]
	return _anyone()[:MAX_ROLE_PROMPTS]


def page_prompts(
	doctype: str | None, view: str | None = "form", *, demo: bool, can_answer: Answerable
) -> list[str]:
	"""Prompts about the record open on the page. Only a form names one record."""
	if view != "form" or not doctype or doctype not in _BY_PAGE:
		return []
	if demo:
		return _DEMO_BY_PAGE[doctype]()[:MAX_PAGE_PROMPTS]
	check = _remembered(can_answer)
	return [text for text, needs in _BY_PAGE[doctype]() if check(needs)][:MAX_PAGE_PROMPTS]


def select_prompts(
	roles: Iterable[str], page: dict | None = None, *, demo: bool, can_answer: Answerable
) -> list[dict[str, str]]:
	"""Page prompts first, as they are about what the user is looking at, then role prompts."""
	page = page or {}
	check = _remembered(can_answer)
	chosen = [
		{"text": text, "kind": "page"}
		for text in page_prompts(page.get("doctype"), page.get("view"), demo=demo, can_answer=check)
	]
	seen = {prompt["text"] for prompt in chosen}
	chosen += [
		{"text": text, "kind": "role"}
		for text in role_prompts(roles, demo=demo, can_answer=check)
		if text not in seen
	]
	return chosen
