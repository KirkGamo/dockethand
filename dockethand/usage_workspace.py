"""The Dockethand usage workspace: number cards and charts for System Managers, on every site.

Created when the app is installed (`after_install`), so a site needs no demo seed to have it. The
cards and charts are made only together with the workspace: at install, or on a migrate that finds
no workspace called "Dockethand usage" (`after_migrate`), so deleting the workspace and migrating
rebuilds it complete. While the workspace exists, a migrate applies the known card renames and does
nothing else: a card or chart an administrator took off the workspace, deleted, recoloured or gave
another role stays that way. When the workspace is rebuilt, a card already calling one of these
methods, or a chart of the same name, is used as it is rather than made again.

The cards and charts call `dockethand.usage`, which answers System Managers only. Each card's record
type is Dockethand Chat Message, which only a System Manager may read, so Desk does not offer the
cards to anyone else either; each chart and the workspace list System Manager as their only role.

Every record carries the module "Dockethand", so uninstalling the app removes them with it.
"""

import json
from collections import Counter

import frappe

from dockethand.access import ADMIN_ROLE
from dockethand.usage_figures import relabel_content

WORKSPACE = "Dockethand usage"
MODULE = "Dockethand"
# Read by System Managers only, so a card on it is offered to nobody else.
CARD_DOCTYPE = "Dockethand Chat Message"
SETTINGS = "Dockethand Settings"
CHART_SOURCE = "Dockethand usage"
METHODS = "dockethand.usage"
COST_CARD_METHOD = f"{METHODS}.estimated_cost"

# Number card colours: Espresso's ink tokens, which follow the theme. Step 9 reads at 7:1 or more on
# the card in light and dark; the CSS colour names the widget would otherwise get ("Yellow" is
# #ffff00) are unreadable on white. The demo's home workspace uses them too.
INK = {
	"blue": "var(--ink-blue-9)",
	"amber": "var(--ink-amber-9)",
	"orange": "var(--ink-orange-9)",
	"red": "var(--ink-red-9)",
}

# (group heading, [(card label, method in dockethand.usage, colour)]). The headings say what the
# cards count.
CARD_GROUPS = [
	(
		"Questions",
		[
			("Questions asked", "questions_asked", "blue"),
			("Dockethand users", "people_using_dockethand", "blue"),
			("Median answer time (s)", "median_answer_time", "amber"),
			("Slowest answer time (s)", "slowest_answer_time", "amber"),
		],
	),
	(
		"Tool calls",
		[
			("Tool calls from the panel", "panel_tool_calls", "blue"),
			("Tool calls over MCP", "mcp_tool_calls", "blue"),
			("Refused: no permission", "permission_refusals", "red"),
			("Refused by settings", "allowlist_refusals", "red"),
		],
	),
	(
		"Proposals",
		[
			("Proposals prepared", "proposals_prepared", "blue"),
			("Proposals signed off", "proposals_signed_off", "blue"),
			("Proposals discarded", "proposals_discarded", "orange"),
			("Proposals expired", "proposals_expired", "orange"),
		],
	),
	(
		"Model usage",
		[
			("Input tokens", "input_tokens", "blue"),
			("Output tokens", "output_tokens", "blue"),
			# Labelled with the price currency when the card is made (`card_label`).
			("Cost estimate", "estimated_cost", "amber"),
		],
	),
]

# Earlier labels, and the label that replaced each. Desk names a card after its label when it is
# made, so a card made under an old label keeps that name until it is renamed here.
RENAMED_CARDS = {"People using Dockethand": "Dockethand users"}

# (chart name, chart type, empty state message, custom options). The names are the ones
# `dockethand.usage.CHARTS` answers for.
CHARTS = [
	(
		"Dockethand questions per day",
		"Bar",
		"No questions in the last 30 days.",
		{"barOptions": {"stacked": 1}},
	),
	(
		"Dockethand tool calls per day",
		"Bar",
		"No tool calls in the last 30 days.",
		{"barOptions": {"stacked": 1}},
	),
	("Dockethand tokens per day", "Line", "No tokens used by the model in the last 30 days.", {}),
	("Dockethand's most used tools", "Bar", "No tool calls in the last 30 days.", {}),
]

# (label, doctype): the records behind the figures, and where prices are set.
SHORTCUTS = [
	("Chat turns", "Dockethand Chat Turn"),
	("Tool log", "Dockethand Tool Log"),
	("Actions", "Dockethand Action"),
	("Chat sessions", "Dockethand Chat Session"),
	("Dockethand settings", SETTINGS),
]

# Kept short so it does not push the cards off a phone screen; docs/architecture.md says more.
NOTE = (
	"Today and the 29 days before it, refreshed at most once a minute. Answer times run from sending "
	"a question to the end of its answer, over completed answers. Proposals count new drafts and "
	"changes to drafts alike; signed off includes writes that then failed. Tokens and cost cover the "
	"model's answers only. Costs are estimates from the prices in Dockethand settings; the provider's "
	"invoice is the record of what was charged."
)

SAVEPOINT = "dockethand_usage_workspace"
FAILED_TITLE = "Dockethand usage workspace setup failed"

# A card as the workspace shows it: (Number Card name, label).
Card = tuple[str, str]


def method_path(method: str) -> str:
	return f"{METHODS}.{method}"


def card_label(label: str, method: str, cost_label: str) -> str:
	return cost_label if method_path(method) == COST_CARD_METHOD else label


def card_values(label: str, method: str, colour: str) -> dict:
	path = method_path(method)
	return {
		"label": label,
		"is_public": 1,
		"module": MODULE,
		"type": "Custom",
		"method": path,
		"document_type": CARD_DOCTYPE,
		# A new card takes the user's default currency, and the widget then shows a count as money.
		# The cost card names its currency in its label instead: the widget formats a currency card
		# to two decimals, which would show a total under half a cent as nothing.
		"currency": "",
		# Otherwise the widget shortens the number to two decimals, and a sub-cent cost reads 0.
		"show_full_number": 1 if path == COST_CARD_METHOD else 0,
		"show_percentage_stats": 0,
		"color": INK[colour],
	}


def chart_values(name: str, kind: str, empty: str, options: dict) -> dict:
	return {
		"chart_name": name,
		"is_public": 1,
		"module": MODULE,
		"chart_type": "Custom",
		"source": CHART_SOURCE,
		"type": kind,
		"timeseries": 0,
		# Mandatory on Dashboard Chart; these charts take no filters.
		"filters_json": "[]",
		"currency": "",
		"empty_state_message": empty,
		"custom_options": json.dumps(options) if options else "",
		"roles": [{"role": ADMIN_ROLE}],
	}


def workspace_content(groups: list[tuple[str, list[Card]]], charts: list[str]) -> list[dict]:
	content = [
		{"id": "head", "type": "header", "data": {"text": f"<b>{WORKSPACE}</b>", "col": 12}},
		{"id": "note", "type": "paragraph", "data": {"text": NOTE, "col": 12}},
	]
	for number, (heading, cards) in enumerate(groups):
		content.append({"id": f"group{number}", "type": "header", "data": {"text": heading, "col": 12}})
		content += [
			{
				"id": f"card{number}_{index}",
				"type": "number_card",
				# A block names its workspace row by the row's label, not by the card.
				"data": {"number_card_name": label, "col": 3},
			}
			for index, (_card, label) in enumerate(cards)
		]
	content += [
		{"id": f"chart{index}", "type": "chart", "data": {"chart_name": chart, "col": 6}}
		for index, chart in enumerate(charts)
	]
	content.append({"id": "shorthead", "type": "header", "data": {"text": "Records", "col": 12}})
	content += [
		{"id": f"short{index}", "type": "shortcut", "data": {"shortcut_name": label, "col": 3}}
		for index, (label, _doctype) in enumerate(SHORTCUTS)
	]
	return content


def shortcut_row(label: str, doctype: str) -> dict:
	# Dockethand Settings is a single record, which opens as a form; the logs open as lists.
	return {
		"label": label,
		"type": "DocType",
		"link_to": doctype,
		"doc_view": "" if doctype == SETTINGS else "List",
	}


def workspace_values(groups: list[tuple[str, list[Card]]], charts: list[str]) -> dict:
	cards = [card for _heading, pairs in groups for card in pairs]
	return {
		"label": WORKSPACE,
		"title": WORKSPACE,
		"module": MODULE,
		"type": "Workspace",
		"public": 1,
		"icon": "dashboard",
		"sequence_id": 50,
		"content": json.dumps(workspace_content(groups, charts)),
		"number_cards": [{"number_card_name": card, "label": label} for card, label in cards],
		"charts": [{"chart_name": chart, "label": chart} for chart in charts],
		"shortcuts": [shortcut_row(label, doctype) for label, doctype in SHORTCUTS],
		"roles": [{"role": ADMIN_ROLE}],
	}


def _insert(doctype: str, values: dict) -> str:
	doc = frappe.get_doc({"doctype": doctype, **values})
	# Site setup run by install and migrate, not a write a user asked for.
	doc.insert(ignore_permissions=True)
	return doc.name


def rename_cards(made: Counter) -> None:
	"""Give a card made under an earlier label its current name and label, on the card, on the
	workspace rows that show it and on the blocks that show those rows."""
	from frappe.model.document import clear_document_cache

	for old, new in RENAMED_CARDS.items():
		method = frappe.db.get_value("Number Card", old, "method")
		if not (method or "").startswith(f"{METHODS}.") or frappe.db.exists("Number Card", new):
			continue
		# Also moves the workspace rows that link to the card.
		frappe.rename_doc("Number Card", old, new)
		frappe.db.set_value("Number Card", new, "label", new)
		for row in frappe.get_all(
			"Workspace Number Card",
			filters={"number_card_name": new, "label": old},
			fields=["name", "parent"],
		):
			frappe.db.set_value("Workspace Number Card", row.name, "label", new)
			content = frappe.db.get_value("Workspace", row.parent, "content")
			frappe.db.set_value("Workspace", row.parent, "content", relabel_content(content, old, new))
			clear_document_cache("Workspace", row.parent)
		made["renamed", "Number Card"] += 1


def ensure_card(made: Counter, label: str, method: str, colour: str) -> Card:
	"""The card that calls `method`, made from its definition when there is none."""
	if name := frappe.db.get_value("Number Card", {"method": method_path(method)}, "name"):
		return name, frappe.db.get_value("Number Card", name, "label") or label
	made["created", "Number Card"] += 1
	return _insert("Number Card", card_values(label, method, colour)), label


def ensure_chart(made: Counter, name: str, kind: str, empty: str, options: dict) -> str:
	if not frappe.db.exists("Dashboard Chart", name):
		_insert("Dashboard Chart", chart_values(name, kind, empty, options))
		made["created", "Dashboard Chart"] += 1
	return name


def ensure_usage_workspace() -> Counter:
	"""Apply the known card renames, and create the usage workspace with its cards and charts when
	there is no workspace. Returns what was done, which is also printed, so an install or a migrate
	says when it made something."""
	# Imported here so the names above load without the settings and figures code: the demo's
	# sidebar step, which Desk's boot imports, takes the workspace's name from this module.
	from dockethand.settings import prices
	from dockethand.usage import cost_card_label

	made: Counter = Counter()
	rename_cards(made)
	if not frappe.db.exists("Workspace", WORKSPACE):
		cost_label = cost_card_label(prices().currency)
		groups = [
			(
				heading,
				[
					ensure_card(made, card_label(label, method, cost_label), method, colour)
					for label, method, colour in cards
				],
			)
			for heading, cards in CARD_GROUPS
		]
		charts = [ensure_chart(made, *chart) for chart in CHARTS]
		_insert("Workspace", workspace_values(groups, charts))
		made["created", "Workspace"] += 1
	for (verb, doctype), count in sorted(made.items()):
		print(f"Usage workspace: {verb} {count} {doctype}")
	return made


def ensure_usage_workspace_on_migrate() -> None:
	"""`ensure_usage_workspace` for `after_migrate`, which must not fail a site's migrate.

	Frappe runs the after-migrate hooks without catching their errors, inside the one transaction
	that also holds the fixtures, dashboards and settings the migrate has just synced, and commits
	it after the last hook (`frappe/migrate.py`, `post_schema_updates`). So the work here goes in a
	savepoint: on failure only this work is undone, the error is logged and the migrate carries on.
	Install calls `ensure_usage_workspace` directly and fails loudly instead.
	"""
	frappe.db.savepoint(SAVEPOINT)
	try:
		ensure_usage_workspace()
	except Exception:
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe.log_error(title=FAILED_TITLE)
		print(f'Dockethand could not set up its usage workspace; see the Error Log titled "{FAILED_TITLE}".')
		return
	frappe.db.release_savepoint(SAVEPOINT)
