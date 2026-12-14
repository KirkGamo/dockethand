"""Off the demo site, a starter prompt is offered only when the user can have it answered (issue #68).

The permissions below are ERPNext's standard ones, read on 14 Dec 2026 from ERPNext 16.63.0 on
Frappe 16.65.0 (`apps/erpnext/erpnext/*/doctype/*/*.json` and `report/*/*.json` in the
`frappe/erpnext:v16.63.0` image): for each record type the roles with read permission at level 0, and
for each report its roles and the record type whose report permission it needs. Only the record types
and reports a starter prompt needs are listed.
"""

import pytest

from dockethand.defaults import DEFAULT_DOCTYPES, DEFAULT_REPORTS
from dockethand.starter_prompts import (
	_BY_PAGE,
	_GENERIC_BY_ROLE,
	MAX_ROLE_PROMPTS,
	Needs,
	page_prompts,
	role_prompts,
	select_prompts,
)

READ = {
	"Batch": {"Item Manager"},
	"Bin": {
		"Purchase Manager",
		"Purchase User",
		"Sales Manager",
		"Sales User",
		"Stock Manager",
		"Stock User",
	},
	"BOM": {
		"Manufacturing Manager",
		"Manufacturing User",
		"Purchase Manager",
		"Purchase User",
		"Stock Manager",
		"Stock User",
	},
	"Customer": {
		"Accounts Manager",
		"Accounts User",
		"Sales Manager",
		"Sales Master Manager",
		"Sales User",
		"Stock Manager",
		"Stock User",
	},
	"Item": {
		"Accounts User",
		"Item Manager",
		"Maintenance User",
		"Manufacturing User",
		"Purchase User",
		"Sales User",
		"Stock Manager",
		"Stock User",
	},
	"Material Request": {
		"Manufacturing Manager",
		"Purchase Manager",
		"Purchase User",
		"Stock Manager",
		"Stock User",
	},
	"Project": {"Projects Manager", "Projects User"},
	"Purchase Order": {"Purchase Manager", "Purchase User", "Stock User"},
	"Purchase Receipt": {"Accounts User", "Purchase User", "Stock Manager", "Stock User"},
	"Quotation": {"Maintenance Manager", "Maintenance User", "Sales Manager", "Sales User"},
	"Sales Invoice": {"Accounts Manager", "Accounts User"},
	"Sales Order": {"Accounts User", "Maintenance User", "Sales Manager", "Sales User", "Stock User"},
	"Serial and Batch Bundle": {
		"Delivery Manager",
		"Delivery User",
		"Manufacturing Manager",
		"Manufacturing User",
		"Purchase Manager",
		"Purchase User",
		"Stock Manager",
		"Stock User",
		"System Manager",
	},
	"Stock Entry": {"Manufacturing Manager", "Manufacturing User", "Stock Manager", "Stock User"},
	"Task": {"HR Manager", "Projects User"},
	"Work Order": {"Manufacturing User", "Stock User"},
}
# Report permission on the record types a report needs it on.
REPORT_ON = {"Purchase Invoice": {"Accounts Manager", "Accounts User", "Auditor", "Purchase User"}}
# Each report's record type and its own roles.
REPORTS = {
	"Accounts Payable": (
		"Purchase Invoice",
		{"Accounts User", "Purchase User", "Accounts Manager", "Auditor"},
	)
}

ROLES = (
	"System Manager",
	"Accounts Manager",
	"Accounts User",
	"Projects Manager",
	"Projects User",
	"Purchase Manager",
	"Purchase User",
	"Sales Manager",
	"Sales User",
	"Manufacturing Manager",
	"Manufacturing User",
	"Stock Manager",
	"Stock User",
)


def standard(roles: set[str], allowed: set[str] | None = None):
	"""The check `api._can_answer` makes, for a user holding `roles` on a site with ERPNext's standard
	permissions, every record type in `allowed` on Dockethand's allowlist and the default reports on it."""
	allowed = set(DEFAULT_DOCTYPES) if allowed is None else allowed

	def can_answer(needs: Needs) -> bool:
		readable = all(doctype in allowed and roles & READ[doctype] for doctype in needs.doctypes)
		runnable = all(
			report in DEFAULT_REPORTS and roles & REPORTS[report][1] and roles & REPORT_ON[REPORTS[report][0]]
			for report in needs.reports
		)
		return bool(readable and runnable)

	return can_answer


def _all_needs() -> set[Needs]:
	offers = [offer for _roles, prompts in _GENERIC_BY_ROLE for offer in prompts()]
	offers += [offer for prompts in _BY_PAGE.values() for offer in prompts()]
	return {needs for _text, needs in offers}


def test_the_fixture_covers_every_need_and_the_defaults_allow_them() -> None:
	for needs in _all_needs():
		for doctype in needs.doctypes:
			assert doctype in READ
			assert doctype in DEFAULT_DOCTYPES
		for report in needs.reports:
			assert report in REPORTS
			assert report in DEFAULT_REPORTS


# What a user holding one ERPNext role is offered on a plain site with standard permissions.
OFFERED = {
	# Reads none of Project, Sales Invoice or Accounts Payable, nor anything else a prompt needs.
	"System Manager": [],
	"Accounts Manager": [
		"Who owes us money more than 30 days overdue?",
		"What do we owe our suppliers?",
		"Which sales invoices are still unpaid?",
	],
	"Accounts User": [
		"Who owes us money more than 30 days overdue?",
		"What do we owe our suppliers?",
		"Which sales invoices are still unpaid?",
	],
	"Projects Manager": [
		"Which projects are over budget or running late?",
		"Which projects are due to finish this month?",
		"How did our completed projects go against budget?",
	],
	"Projects User": [
		"Which projects are over budget or running late?",
		"Which projects are due to finish this month?",
		"How did our completed projects go against budget?",
	],
	"Purchase Manager": [
		"Which purchase orders are late?",
		"What is arriving this week?",
		"Which material requests are still open?",
	],
	"Purchase User": [
		"Which purchase orders are late?",
		"What is arriving this week?",
		"Which material requests are still open?",
	],
	"Sales Manager": [
		"Which sales orders are still to be delivered?",
		"Which quotations are still open?",
		"Which sales orders are late for delivery?",
	],
	"Sales User": [
		"Which sales orders are still to be delivered?",
		"Which quotations are still open?",
		"Which sales orders are late for delivery?",
	],
	# Reads no Work Order; topped up with the one prompt it can have answered.
	"Manufacturing Manager": ["Which material requests are still open?"],
	"Manufacturing User": [
		"Which work orders are in progress?",
		"Which work orders are late?",
		"Which work orders have not started?",
	],
	"Stock Manager": [
		"What do we need to reorder?",
		"What have we received this week?",
		"Which material requests are still open?",
	],
	"Stock User": [
		"What do we need to reorder?",
		"What have we received this week?",
		"Which material requests are still open?",
	],
}


@pytest.mark.parametrize("role", ROLES)
def test_each_role_on_its_own_is_offered_only_what_it_can_have_answered(role: str) -> None:
	check = standard({role})
	offered = role_prompts([role], demo=False, can_answer=check)
	assert offered == OFFERED[role]
	everything = {text: needs for _roles, prompts in _GENERIC_BY_ROLE for text, needs in prompts()}
	assert all(check(everything[text]) for text in offered)


@pytest.mark.parametrize(
	"role", [role for role in ROLES if role not in ("System Manager", "Manufacturing Manager")]
)
def test_a_common_role_gets_three_from_its_own_group(role: str) -> None:
	group = next(prompts for wanted, prompts in _GENERIC_BY_ROLE if role in wanted)
	assert role_prompts([role], demo=False, can_answer=standard({role})) == [text for text, _ in group()]


def test_a_failing_prompt_is_topped_up_from_the_other_groups_in_order() -> None:
	# Sales Invoice is not on the allowlist: the accounts group keeps only the payables prompt, then the
	# Accounts User is topped up from the next groups it can read.
	allowed = set(DEFAULT_DOCTYPES) - {"Sales Invoice"}
	offered = role_prompts(["Accounts User"], demo=False, can_answer=standard({"Accounts User"}, allowed))
	assert offered == [
		"What do we owe our suppliers?",
		"Which sales orders are still to be delivered?",
		"Which sales orders are late for delivery?",
	]


def test_a_user_in_no_group_is_offered_what_any_group_has_for_them() -> None:
	offered = role_prompts(["Maintenance User"], demo=False, can_answer=standard({"Maintenance User"}))
	assert offered == [
		"Which sales orders are still to be delivered?",
		"Which quotations are still open?",
		"Which sales orders are late for delivery?",
	]


def test_no_prompt_repeats_when_groups_share_one() -> None:
	offered = role_prompts(
		["Manufacturing Manager"], demo=False, can_answer=standard({"Manufacturing Manager"})
	)
	assert len(offered) == len(set(offered))
	every = role_prompts(["Administrator"], demo=False, can_answer=lambda needs: True)
	assert len(every) == MAX_ROLE_PROMPTS == len(set(every))


def test_nothing_answerable_offers_nothing() -> None:
	assert role_prompts(["System Manager"], demo=False, can_answer=lambda needs: False) == []
	assert (
		select_prompts(
			["Stock User"], {"view": "form", "doctype": "Item"}, demo=False, can_answer=lambda needs: False
		)
		== []
	)


def test_page_prompts_are_checked_too() -> None:
	# A Projects Manager reads Project but not Task, so the overdue-tasks prompt is left out.
	offered = page_prompts("Project", "form", demo=False, can_answer=standard({"Projects Manager"}))
	assert offered == ["How is this project tracking against its budget?"]
	# A Stock User reads Item, Bin and Purchase Order.
	assert len(page_prompts("Item", "form", demo=False, can_answer=standard({"Stock User"}))) == 2


def test_the_check_is_asked_once_for_each_set_of_needs() -> None:
	asked: list[Needs] = []

	def counting(needs: Needs) -> bool:
		asked.append(needs)
		return False

	select_prompts(["Stock User"], {"view": "form", "doctype": "Work Order"}, demo=False, can_answer=counting)
	assert len(asked) == len(set(asked))


@pytest.mark.parametrize("doctype", ["Batch", "Item", "Project", "Sales Invoice", "Work Order", None])
def test_the_demo_site_is_never_filtered(doctype: str | None) -> None:
	def refuse(needs: Needs) -> bool:
		raise AssertionError("the demo site's prompts are not checked")

	chosen = select_prompts(
		["Stock User"], {"view": "form", "doctype": doctype}, demo=True, can_answer=refuse
	)
	assert len([prompt for prompt in chosen if prompt["kind"] == "role"]) == 3
