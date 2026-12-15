"""The usage workspace the app creates at install and keeps present on migrate
(dockethand/usage_workspace.py), against a stand-in for the frappe calls it makes."""

import ast
import copy
import importlib
import json
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from dockethand import hooks

ROOT = Path(__file__).resolve().parent.parent / "dockethand"
ENSURE = "dockethand.usage_workspace.ensure_usage_workspace"


class FakeSite:
	"""Records by doctype and name, and every write made to them."""

	def __init__(self) -> None:
		self.records: dict[str, dict[str, dict[str, Any]]] = {}
		self.writes: list[tuple[str, ...]] = []
		self.currency = "USD"

	def table(self, doctype: str) -> dict[str, dict[str, Any]]:
		return self.records.setdefault(doctype, {})

	def find(self, doctype: str, match: str | dict) -> str | None:
		if isinstance(match, str):
			return match if match in self.table(doctype) else None
		for name, values in self.table(doctype).items():
			if all(values.get(key) == value for key, value in match.items()):
				return name
		return None


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[types.ModuleType, FakeSite]]:
	state = FakeSite()
	fake = types.ModuleType("frappe")

	def get_value(doctype: str, match: str | dict, field: str) -> Any:
		name = state.find(doctype, match)
		if name is None:
			return None
		return name if field == "name" else state.table(doctype)[name].get(field)

	def set_value(doctype: str, name: str, field: str, value: Any) -> None:
		state.table(doctype)[name][field] = value
		state.writes.append(("set", doctype, name, field))

	def get_all(doctype: str, filters: dict, fields: list[str]) -> list[types.SimpleNamespace]:
		return [
			types.SimpleNamespace(name=name, **{key: values.get(key) for key in fields if key != "name"})
			for name, values in state.table(doctype).items()
			if all(values.get(key) == value for key, value in filters.items())
		]

	def rename_doc(doctype: str, old: str, new: str) -> None:
		state.table(doctype)[new] = state.table(doctype).pop(old)
		# Frappe moves every link to the renamed record, the workspace's rows among them.
		for row in state.table("Workspace Number Card").values():
			if row["number_card_name"] == old:
				row["number_card_name"] = new
		state.writes.append(("rename", doctype, old, new))

	class Doc:
		def __init__(self, values: dict[str, Any]) -> None:
			self.values = values
			self.name = ""

		def insert(self, ignore_permissions: bool = False) -> None:
			doctype = self.values["doctype"]
			name = self.values.get("chart_name") or self.values["label"]
			# Number Card names itself after its label, with a number when the name is taken.
			if name in state.table(doctype):
				name = f"{name}-1"
			self.name = name
			state.table(doctype)[name] = copy.deepcopy(self.values)
			state.writes.append(("insert", doctype, name))

	fake.db = types.SimpleNamespace(
		get_value=get_value, set_value=set_value, exists=lambda doctype, name: state.find(doctype, name)
	)
	fake.get_all = get_all
	fake.rename_doc = rename_doc
	fake.get_doc = Doc
	document = types.ModuleType("frappe.model.document")
	document.clear_document_cache = lambda doctype, name: None
	settings = types.ModuleType("dockethand.settings")
	settings.prices = lambda: types.SimpleNamespace(currency=state.currency)
	usage = types.ModuleType("dockethand.usage")
	usage.cost_card_label = lambda currency: f"Cost estimate ({currency or 'USD'})"
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.setitem(sys.modules, "frappe.model", types.ModuleType("frappe.model"))
	monkeypatch.setitem(sys.modules, "frappe.model.document", document)
	monkeypatch.setitem(sys.modules, "dockethand.settings", settings)
	monkeypatch.setitem(sys.modules, "dockethand.usage", usage)
	monkeypatch.delitem(sys.modules, "dockethand.usage_workspace", raising=False)
	module = importlib.import_module("dockethand.usage_workspace")
	yield module, state
	sys.modules.pop("dockethand.usage_workspace", None)


def _inserted(state: FakeSite, doctype: str) -> list[str]:
	return [write[2] for write in state.writes if write[:2] == ("insert", doctype)]


def _installed(module: types.ModuleType, state: FakeSite) -> None:
	module.ensure_usage_workspace()
	state.writes.clear()


def test_an_install_creates_the_cards_charts_and_workspace(
	site: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, state = site
	state.currency = "NZD"
	made = module.ensure_usage_workspace()
	assert made == {
		("created", "Number Card"): 15,
		("created", "Dashboard Chart"): 4,
		("created", "Workspace"): 1,
	}
	workspace = state.table("Workspace")["Dockethand usage"]
	labels = [label for _heading, cards in module.CARD_GROUPS for label, _method, _colour in cards]
	labels[-1] = "Cost estimate (NZD)"
	assert [row["label"] for row in workspace["number_cards"]] == labels
	assert [row["number_card_name"] for row in workspace["number_cards"]] == labels
	assert [row["chart_name"] for row in workspace["charts"]] == [chart[0] for chart in module.CHARTS]
	assert [row["role"] for row in workspace["roles"]] == ["System Manager"]
	assert workspace["public"] == 1
	for chart in state.table("Dashboard Chart").values():
		assert [row["role"] for row in chart["roles"]] == ["System Manager"]
		assert chart["source"] == "Dockethand usage"
	for card in state.table("Number Card").values():
		assert card["document_type"] == "Dockethand Chat Message"
		assert card["currency"] == ""
	# Uninstalling the app removes what its module names.
	for doctype in ("Number Card", "Dashboard Chart", "Workspace"):
		assert {record["module"] for record in state.table(doctype).values()} == {"Dockethand"}
	out = capsys.readouterr().out
	assert "Usage workspace: created 15 Number Card" in out
	assert "Usage workspace: created 1 Workspace" in out


def test_the_workspace_blocks_name_rows_that_exist(site: tuple[types.ModuleType, FakeSite]) -> None:
	module, _state = site

	cards = [(label, label) for _heading, group in module.CARD_GROUPS for label, _method, _colour in group]
	charts = [chart[0] for chart in module.CHARTS]
	values = module.workspace_values([("Cards", cards)], charts)
	blocks = json.loads(values["content"])
	rows = {row["label"] for row in values["number_cards"]}
	assert {b["data"]["number_card_name"] for b in blocks if b["type"] == "number_card"} == rows
	assert [b["data"]["chart_name"] for b in blocks if b["type"] == "chart"] == charts
	shortcuts = [row["label"] for row in values["shortcuts"]]
	assert [b["data"]["shortcut_name"] for b in blocks if b["type"] == "shortcut"] == shortcuts


def test_nothing_changes_when_everything_is_present(
	site: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, state = site
	_installed(module, state)
	before = copy.deepcopy(state.records)
	capsys.readouterr()
	assert module.ensure_usage_workspace() == {}
	assert state.writes == []
	assert state.records == before
	assert capsys.readouterr().out == ""


def test_a_missing_card_is_restored_and_the_workspace_left_as_it_is(
	site: tuple[types.ModuleType, FakeSite],
) -> None:
	module, state = site
	_installed(module, state)
	workspace = copy.deepcopy(state.table("Workspace")["Dockethand usage"])
	del state.table("Number Card")["Tool calls over MCP"]
	assert module.ensure_usage_workspace() == {("created", "Number Card"): 1}
	assert _inserted(state, "Number Card") == ["Tool calls over MCP"]
	assert state.table("Number Card")["Tool calls over MCP"]["method"] == "dockethand.usage.mcp_tool_calls"
	assert state.table("Workspace")["Dockethand usage"] == workspace


def test_missing_charts_and_a_missing_workspace_are_restored(site: tuple[types.ModuleType, FakeSite]) -> None:
	module, state = site
	_installed(module, state)
	del state.table("Dashboard Chart")["Dockethand tokens per day"]
	del state.table("Workspace")["Dockethand usage"]
	assert module.ensure_usage_workspace() == {("created", "Dashboard Chart"): 1, ("created", "Workspace"): 1}
	assert _inserted(state, "Number Card") == []


def test_an_edited_workspace_card_and_chart_are_left_alone(site: tuple[types.ModuleType, FakeSite]) -> None:
	module, state = site
	_installed(module, state)
	workspace = state.table("Workspace")["Dockethand usage"]
	# Rearranged by an administrator: a card and every chart taken off, the blocks reordered.
	workspace["number_cards"] = workspace["number_cards"][1:]
	workspace["charts"] = []
	workspace["content"] = json.dumps(list(reversed(json.loads(workspace["content"]))))
	state.table("Number Card")["Input tokens"]["color"] = "Green"
	state.table("Dashboard Chart")["Dockethand tokens per day"]["roles"] = [{"role": "Accounts Manager"}]
	before = copy.deepcopy(state.records)
	assert module.ensure_usage_workspace() == {}
	assert state.writes == []
	assert state.records == before


def test_a_card_is_found_by_its_method_whatever_it_is_called(site: tuple[types.ModuleType, FakeSite]) -> None:
	module, state = site
	_installed(module, state)
	cards = state.table("Number Card")
	cards["Answers given"] = {**cards.pop("Questions asked"), "label": "Answers given"}
	del state.table("Workspace")["Dockethand usage"]
	module.ensure_usage_workspace()
	assert _inserted(state, "Number Card") == []
	rows = state.table("Workspace")["Dockethand usage"]["number_cards"]
	assert rows[0] == {"number_card_name": "Answers given", "label": "Answers given"}


def _old_people_card(module: types.ModuleType, state: FakeSite, method: str) -> None:
	_installed(module, state)
	cards = state.table("Number Card")
	cards["People using Dockethand"] = {
		**cards.pop("Dockethand users"),
		"label": "People using Dockethand",
		"method": method,
	}
	state.table("Workspace Number Card")["row1"] = {
		"parent": "Dockethand usage",
		"number_card_name": "People using Dockethand",
		"label": "People using Dockethand",
	}
	workspace = state.table("Workspace")["Dockethand usage"]
	workspace["content"] = module.relabel_content(
		workspace["content"], "Dockethand users", "People using Dockethand"
	)
	state.writes.clear()


def test_a_card_under_its_old_label_is_renamed_on_the_card_its_row_and_its_block(
	site: tuple[types.ModuleType, FakeSite],
) -> None:
	module, state = site
	_old_people_card(module, state, "dockethand.usage.people_using_dockethand")
	assert module.ensure_usage_workspace() == {("renamed", "Number Card"): 1}
	assert "People using Dockethand" not in state.table("Number Card")
	assert state.table("Number Card")["Dockethand users"]["label"] == "Dockethand users"
	assert state.table("Workspace Number Card")["row1"]["label"] == "Dockethand users"
	assert state.table("Workspace Number Card")["row1"]["number_card_name"] == "Dockethand users"
	blocks = json.loads(state.table("Workspace")["Dockethand usage"]["content"])
	names = [block["data"]["number_card_name"] for block in blocks if block["type"] == "number_card"]
	assert "Dockethand users" in names and "People using Dockethand" not in names
	assert _inserted(state, "Number Card") == []
	assert module.ensure_usage_workspace() == {}


def test_someone_elses_card_under_the_old_label_is_not_renamed(
	site: tuple[types.ModuleType, FakeSite],
) -> None:
	module, state = site
	_old_people_card(module, state, "custom_app.cards.people")
	assert module.ensure_usage_workspace() == {("created", "Number Card"): 1}
	assert state.table("Number Card")["People using Dockethand"]["method"] == "custom_app.cards.people"
	assert _inserted(state, "Number Card") == ["Dockethand users"]


def test_install_and_migrate_run_it_after_the_settings_defaults() -> None:
	for hook in (hooks.after_install, hooks.after_migrate):
		assert ENSURE in hook
		assert hook.index("dockethand.settings.ensure_defaults") < hook.index(ENSURE)


def test_the_app_builds_it_without_the_demo_and_the_seed_no_longer_does() -> None:
	source = (ROOT / "usage_workspace.py").read_text(encoding="utf-8")
	assert "dockethand.demo" not in source
	assert not (ROOT / "demo" / "steps" / "usage.py").exists()
	seed = (ROOT / "demo" / "seed.py").read_text(encoding="utf-8")
	assert "usage" not in seed
	site_step = (ROOT / "demo" / "steps" / "site.py").read_text(encoding="utf-8")
	assert "from dockethand.usage_workspace import WORKSPACE as USAGE_WORKSPACE" in site_step


def _assigned(path: Path) -> dict[str, Any]:
	tree = ast.parse(path.read_text(encoding="utf-8"))
	values = {}
	for node in tree.body:
		if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
			try:
				values[node.targets[0].id] = ast.literal_eval(node.value)
			except ValueError:
				values[node.targets[0].id] = node.value
	return values


def test_the_definitions_match_the_methods_and_charts_that_answer_them(
	site: tuple[types.ModuleType, FakeSite],
) -> None:
	module, _state = site

	usage = _assigned(ROOT / "usage.py")
	methods = [method for _heading, cards in module.CARD_GROUPS for _label, method, _colour in cards]
	assert sorted(methods) == sorted(
		ast.unparse(usage["CARD_METHODS"]).strip("()").replace(" ", "").split(",")
	)
	assert module.COST_CARD_METHOD == usage["COST_CARD_METHOD"]
	assert module.CHART_SOURCE == usage["SOURCE"]
	charts = [usage[name] for name in ("QUESTIONS_CHART", "TOOLS_CHART", "TOKENS_CHART", "TOP_TOOLS_CHART")]
	assert [chart[0] for chart in module.CHARTS] == charts
	assert module.ADMIN_ROLE == _assigned(ROOT / "access.py")["ADMIN_ROLE"]
	assert module.MODULE == (ROOT / "modules.txt").read_text(encoding="utf-8").strip()
	colours = {colour for _heading, cards in module.CARD_GROUPS for _label, _method, colour in cards}
	assert colours <= set(module.INK)


def test_the_people_card_is_labelled_dockethand_users_and_an_old_card_is_renamed(
	site: tuple[types.ModuleType, FakeSite],
) -> None:
	module, _state = site

	labels = [label for _heading, cards in module.CARD_GROUPS for label, _method, _colour in cards]
	assert "Dockethand users" in labels
	assert "People using Dockethand" not in labels
	assert len(labels) == len({label.lower() for label in labels})
	assert module.RENAMED_CARDS == {"People using Dockethand": "Dockethand users"}
	assert all(new in labels and old not in labels for old, new in module.RENAMED_CARDS.items())
