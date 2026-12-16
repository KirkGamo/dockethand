"""Nothing the model or a plain site's users are given names the demo's records (issues #68 and #71)
or speaks the demo's trade: GST, steel, heats and mills (issue #97).

The demo's names are read from `dockethand/demo/data/`, so these tests keep guarding as the data
changes. Only the demo site's starter prompts may name them.
"""

import ast
import json
import re
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

from dockethand.agent.prompts import build_system_prompt
from dockethand.agent.replay import ReplayScript
from dockethand.agent.tooling import UserContext
from dockethand.demo.data import company, heats, items, manufacturing, parties, projects
from dockethand.mcp.protocol import UNTRUSTED_NOTE
from dockethand.starter_prompts import Needs, page_prompts, role_prompts, select_prompts
from dockethand.tools.inputs import TOOL_DEFS
from dockethand.tools.report_filters import REPORT_FILTERS, accepted_text
from tests.test_writes_stubbed import fake_frappe, writes

APP = Path(__file__).resolve().parent.parent / "dockethand"
SCRIPT_PATH = APP / "demo" / "data" / "replay.json"


def _default_script() -> dict:
	"""`dockethand.clients.DEFAULT_SCRIPT`, read from the source: the module imports Frappe."""
	tree = ast.parse((APP / "clients.py").read_text(encoding="utf-8"))
	for node in tree.body:
		if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "DEFAULT_SCRIPT":
			return ast.literal_eval(node.value)
	raise AssertionError("DEFAULT_SCRIPT not found in dockethand/clients.py")


DEFAULT_SCRIPT = _default_script()


def _short(name: str) -> str:
	return name.removesuffix(" Ltd")


def _demo_names() -> frozenset[str]:
	party_names = [party.name for party in (*parties.SUPPLIERS, *parties.CUSTOMERS)]
	mills = [mill.name for mill in heats.MILLS]
	names = {
		company.COMPANY,
		_short(company.COMPANY),
		"Tasman Ridge",
		company.HOLIDAY_LIST,
		heats.RECALLED_HEAT,
		*(item.code for item in items.ITEMS),
		*(bom.item for bom in manufacturing.BOMS),
		*(group for group in items.ITEM_GROUPS if group != "Services"),
		*parties.SUPPLIER_GROUPS,
		*parties.CUSTOMER_GROUPS,
		*company.WAREHOUSES,
		*(project.name for project in projects.PROJECTS),
		*party_names,
		*mills,
		*(_short(name) for name in (*party_names, *mills)),
		*(item.name for item in items.ITEMS),
		*(f"{centre} - {company.ABBR}" for centre in company.COST_CENTRES),
	}
	# How people shorten a party or project in a question: "Coastal", "Harbour", "Pacific Fasteners".
	names |= {
		name.split()[0]
		for name in (*party_names, *mills, *(project.name for project in projects.PROJECTS))
		if len(name.split()[0]) > 3
	}
	return frozenset(names - ORDINARY)


# Single words among the demo's names that any text may use in their everyday sense. The demo's
# full names that hold them ("Summit Build Group", "Steel Sections") are still checked.
ORDINARY = frozenset(
	{"Plate", "Fasteners", "Services", "Summit", "Commercial", "Developers", "Councils", "Hilltop", "Pacific"}
)
DEMO_NAMES = _demo_names()


def anything(needs: Needs) -> bool:
	return True


def _named(text: str) -> list[str]:
	return sorted(name for name in DEMO_NAMES if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text))


def test_the_list_of_demo_names_covers_what_the_issues_found() -> None:
	for name in ("310UB40", "FAS-M20-60", "PF-18", "HR24117", "Pacific Fasteners", "Coastal", "Harbour"):
		assert name in DEMO_NAMES
	assert _named("Have bolt prices from Pacific Fasteners gone up?") == ["Pacific Fasteners"]
	assert _named("Only items in this group, e.g. Plate or Fasteners.") == []


# Starter prompts

# ERPNext's own roles, alone and as the demo users hold them, plus none at all.
ROLE_SETS = [
	[],
	["Dockethand User"],
	*(
		[role]
		for role in (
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
	),
	["System Manager", "Accounts Manager", "Projects Manager", "Dockethand User"],
	["Projects Manager", "Projects User", "Sales User", "Purchase User", "Stock User"],
	["Purchase Manager", "Purchase User", "Purchase Master Manager", "Stock User", "Item Manager"],
	["Manufacturing User", "Stock User", "Dockethand User"],
]
PAGE_DOCTYPES = ["Batch", "Item", "Project", "Sales Invoice", "Work Order", "Customer", None]


@pytest.mark.parametrize("roles", ROLE_SETS)
def test_a_plain_site_offers_no_prompt_that_names_a_demo_record(roles: list[str]) -> None:
	texts = role_prompts(roles, demo=False, can_answer=anything)
	assert len(texts) == 3
	for text in texts:
		assert _named(text) == [], text


@pytest.mark.parametrize("doctype", PAGE_DOCTYPES)
def test_a_plain_site_offers_no_page_prompt_that_names_a_demo_record(doctype: str | None) -> None:
	for roles in ROLE_SETS:
		for prompt in select_prompts(
			roles, {"view": "form", "doctype": doctype}, demo=False, can_answer=anything
		):
			assert _named(prompt["text"]) == [], prompt


def test_a_plain_site_talks_of_batches_not_heats() -> None:
	assert not any("heat" in text for text in page_prompts("Batch", "form", demo=False, can_answer=anything))
	assert all("heat" in text for text in page_prompts("Batch", "form", demo=True, can_answer=anything))


@pytest.mark.parametrize("roles", ROLE_SETS)
def test_plain_prompts_are_written_in_the_house_style(roles: list[str]) -> None:
	for text in role_prompts(roles, demo=False, can_answer=anything):
		assert text[0].isupper() and text.endswith("?") and "!" not in text


def test_a_replay_fallback_on_a_plain_site_offers_nothing_from_the_demo() -> None:
	script = ReplayScript.from_data(json.loads(SCRIPT_PATH.read_text(encoding="utf-8")))
	for roles in ROLE_SETS:
		answer = script.fallback_for(role_prompts(roles, demo=False, can_answer=anything))
		assert answer.startswith(script.fallback)
		assert _named(answer) == [], answer


# What the model is given


def _model_texts() -> list[tuple[str, str]]:
	texts = []
	for tool in TOOL_DEFS:
		texts.append((tool.name, tool.description + UNTRUSTED_NOTE))
		texts.append((f"{tool.name} input", json.dumps(tool.input_model.model_json_schema())))
	for report, specs in REPORT_FILTERS.items():
		texts.append((f"{report} filters", accepted_text(specs)))
	user = UserContext("jo@example.com", "Jo Bloggs", ("Stock User",), "Example Ltd", "USD", "UTC")
	texts.append(("system prompt", build_system_prompt(user)))
	return texts


@pytest.mark.parametrize(("where", "text"), _model_texts(), ids=lambda value: str(value)[:40])
def test_nothing_sent_to_the_model_names_a_demo_record(where: str, text: str) -> None:
	assert _named(text) == [], where


# The demo's trade. Tax is "tax" or the template's own name, and a batch is a batch. Tool and field
# names (`trace_heat`, `heat`, `mill_certificate`) are part of the tool contract and are not words a
# user reads; hyphenated forms such as "mill-certificate" are.
TRADE_WORDS = re.compile(r"(?<![\w])(gst|steel|mills?|heats?|sections?|certificates?)(?![\w])", re.IGNORECASE)


def trade_words(text: str) -> list[str]:
	"""The demo's trade words in `text`, lower case, each once."""
	return sorted({found.casefold() for found in TRADE_WORDS.findall(text)})


def _descriptions(schema: object) -> list[str]:
	"""Every description in a JSON schema, at any depth."""
	if isinstance(schema, dict):
		found = [schema["description"]] if isinstance(schema.get("description"), str) else []
		return found + [text for value in schema.values() for text in _descriptions(value)]
	if isinstance(schema, list):
		return [text for value in schema for text in _descriptions(value)]
	return []


def _plain_texts() -> list[tuple[str, str]]:
	texts = []
	for tool in TOOL_DEFS:
		texts.append((tool.name, tool.description))
		texts.append((f"{tool.name} activity", tool.activity))
		texts += [
			(f"{tool.name} input", text) for text in _descriptions(tool.input_model.model_json_schema())
		]
	for script in DEFAULT_SCRIPT["scripts"]:
		texts.append(("default script", json.dumps(script)))
	for roles in ROLE_SETS:
		texts += [("role prompt", text) for text in role_prompts(roles, demo=False, can_answer=anything)]
		for doctype in PAGE_DOCTYPES:
			texts += [
				(f"{doctype} prompt", prompt["text"])
				for prompt in select_prompts(
					roles, {"view": "form", "doctype": doctype}, demo=False, can_answer=anything
				)
			]
	return list(dict.fromkeys(texts))


def test_the_trade_words_are_caught_as_words() -> None:
	assert trade_words("Prices and GST worked out. Where did this steel go? Heats from the mill.") == [
		"gst",
		"heats",
		"mill",
		"steel",
	]
	assert trade_words("trace_heat takes heat_number and mill_certificate") == []
	assert trade_words("A mill-certificate for each steel-section") == [
		"certificate",
		"mill",
		"section",
		"steel",
	]


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	yield from fake_frappe(monkeypatch)


def test_the_tax_lines_on_a_docket_name_no_country_s_tax(stub: types.ModuleType) -> None:
	module = writes()
	assert module.tax_assumption("Sales Tax - X") == "Tax from the company's default template, Sales Tax - X."
	for line in (
		module.tax_assumption("Sales Tax - X"),
		module.no_tax_assumption("Example Ltd", "purchase"),
		module.no_tax_assumption("Example Ltd", "sales"),
	):
		assert trade_words(line) == [], line


@pytest.mark.parametrize(("where", "text"), _plain_texts(), ids=lambda value: str(value)[:40])
def test_a_plain_site_is_not_spoken_to_in_the_demos_trade(where: str, text: str) -> None:
	assert trade_words(text) == [], where


def test_the_default_script_calls_a_tool_that_needs_no_record() -> None:
	(call,) = DEFAULT_SCRIPT["scripts"][0]["turns"][0]["tool_calls"]
	tool = next(tool for tool in TOOL_DEFS if tool.name == call["name"])
	tool.input_model(**call["input"])
	assert _named(json.dumps(DEFAULT_SCRIPT)) == []
