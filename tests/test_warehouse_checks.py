"""Warehouse checks shared by purchase orders and material requests: a named warehouse is looked for in
the document's company first and refused when it cannot take stock, a material request falls back to
the company's default warehouse, and the reorder note is measured where the line goes. Run against the
stand-in `frappe` from test_writes_stubbed."""

import importlib
import types
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest

from dockethand.agent.tooling import ToolError
from tests.test_writes_stubbed import ctx, fake_frappe, writes

COMPANY = "Tasman Ridge Structures Ltd"
OTHER = "Other Co Ltd"
STORE = "Consumables Store - TRS"
STORES = "Stores - TRS"
YARD = "Raw Steel Yard - TRS"

# name -> (warehouse_name, company, is_group, disabled)
WAREHOUSES = {
	STORE: ("Consumables Store", COMPANY, 0, 0),
	STORES: ("Stores", COMPANY, 0, 0),
	YARD: ("Raw Steel Yard", COMPANY, 0, 0),
	"Stores - OTH": ("Stores", OTHER, 0, 0),
	"Yard - OTH": ("Yard", OTHER, 0, 0),
	"All Warehouses - TRS": ("All Warehouses", COMPANY, 1, 0),
	"Old Shed - TRS": ("Old Shed", COMPANY, 0, 1),
}


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	yield from fake_frappe(monkeypatch)


def warehouse_rows(
	filters: dict[str, Any] | None, or_filters: list[list[Any]] | None
) -> list[dict[str, Any]]:
	"""The warehouses `frappe.get_list` would return for a name, a company and LIKE filters."""
	rows = []
	for name, (title, company, group, disabled) in WAREHOUSES.items():
		row = {
			"name": name,
			"warehouse_name": title,
			"company": company,
			"is_group": group,
			"disabled": disabled,
		}
		if any(row.get(key) != value for key, value in (filters or {}).items()):
			continue
		if or_filters and not any(
			str(condition[2]).strip("%").casefold() in str(row[condition[0]]).casefold()
			for condition in or_filters
		):
			continue
		rows.append(row)
	return rows


@pytest.fixture
def lookup(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
	"""`writes` with the real `find_record` and `named_warehouse`, reading the warehouses above."""
	module = writes()
	base = importlib.import_module("dockethand.tools.base")
	monkeypatch.setattr(base, "key_fields", lambda doctype: ["name", "warehouse_name"])
	monkeypatch.setattr(base, "title_field", lambda doctype: "warehouse_name")
	monkeypatch.setattr(module, "require", lambda *doctypes: None)
	module.reads = []

	def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
		assert doctype == "Warehouse"
		module.reads.append(kwargs.get("filters"))
		return warehouse_rows(kwargs.get("filters"), kwargs.get("or_filters"))

	stub.get_list = get_list
	return module


def named(module: types.ModuleType, text: str) -> str:
	return module.named_warehouse(text, COMPANY, "this order", "Could not prepare a purchase order")


def test_a_name_two_companies_share_is_found_in_the_orders_company(lookup: types.ModuleType) -> None:
	assert named(lookup, "Stores") == STORES
	assert {"company": COMPANY} in lookup.reads


def test_without_a_company_the_same_words_are_ambiguous(lookup: types.ModuleType) -> None:
	with pytest.raises(ToolError, match="Several Warehouse records match 'Stores'"):
		lookup.find_record("Warehouse", "Stores")


def test_a_name_still_ambiguous_in_the_company_keeps_the_message(lookup: types.ModuleType) -> None:
	with pytest.raises(ToolError, match="Several Warehouse records match 'Store'") as raised:
		named(lookup, "Store")
	# Only the company's own warehouses are offered.
	assert STORE in str(raised.value) and STORES in str(raised.value)
	assert "OTH" not in str(raised.value)


def test_a_name_found_only_in_another_company_is_refused_not_swapped(lookup: types.ModuleType) -> None:
	with pytest.raises(ToolError, match=f"belongs to {OTHER}, not {COMPANY}") as raised:
		named(lookup, "Yard - OTH")
	assert (
		raised.value.summary
		== f"Could not prepare a purchase order: Yard - OTH is not a warehouse of {COMPANY}"
	)


def test_an_exact_id_is_used_whatever_the_company(lookup: types.ModuleType) -> None:
	assert (
		lookup.find_record("Warehouse", "Stores - OTH", within={"company": COMPANY})["name"] == "Stores - OTH"
	)


# Material requests


def stock_item(code: str, warehouse: str | None) -> dict[str, Any]:
	return {
		"name": code,
		"item_name": code,
		"description": code,
		"stock_uom": "Nos",
		"is_stock_item": 1,
		"default_warehouse": warehouse,
		"reorder_warehouse": None,
		"lead_time_days": 3,
	}


ITEMS = {
	"FAS-M20-60": stock_item("FAS-M20-60", STORE),
	"OAK-BOARD-25": stock_item("OAK-BOARD-25", None),
	# Item Reorder has no company: this one's reorder warehouse is another company's.
	"PLY-17": {**stock_item("PLY-17", None), "reorder_warehouse": "Yard - OTH"},
	"PINE-50": {**stock_item("PINE-50", "Stores - OTH"), "reorder_warehouse": YARD},
}


@pytest.fixture
def request_tool(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
	"""`build_material_request` with its reads replaced. `module.reads` sets the company's default
	warehouse and the project's site store."""
	module = writes()
	module.reads = {"company_default": STORES, "store": None}
	stub.permitted = {"Material Request"}
	monkeypatch.setattr(module, "require", lambda *doctypes: None)
	monkeypatch.setattr(module, "unreadable", lambda doctype: None)
	monkeypatch.setattr(module, "site_today", lambda now: date(2026, 12, 10))
	module.within = []

	def find_record(
		doctype: str, text: str, fields: list[str] | None = None, within: dict[str, Any] | None = None
	) -> dict[str, Any]:
		if doctype == "Project":
			return {"name": "PROJ-0002", "project_name": "Harbour Warehouse"}
		module.within.append(within)
		if text not in WAREHOUSES:
			raise ToolError(f"No Warehouse has an ID or name containing {text!r}.")
		_title, company, group, disabled = WAREHOUSES[text]
		return {"name": text, "company": company, "is_group": group, "disabled": disabled}

	monkeypatch.setattr(module, "find_record", find_record)
	monkeypatch.setattr(module, "project_site_store", lambda project: module.reads["store"])
	monkeypatch.setattr(
		module, "resolve_items", lambda texts, company, hints, assumptions: [ITEMS[text] for text in texts]
	)
	monkeypatch.setattr(module, "work_order_sources", lambda codes, company, project: {})
	monkeypatch.setattr(module, "bom_components", lambda codes: {})
	monkeypatch.setattr(module, "purchase_packs", lambda codes: {})
	monkeypatch.setattr(module, "reorder_check", lambda item, quantity, this, warehouse: (None, None))
	stub.get_cached_value = lambda doctype, name, field: module.reads["company_default"]

	def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
		assert doctype == "Warehouse"
		return [row for row in warehouse_rows(None, None) if row["name"] == kwargs["filters"]["name"]]

	stub.get_list = get_list
	return module


def request(*codes: str, **extra: Any) -> Any:
	from dockethand.tools.inputs import ProposeMaterialRequestInput

	return ProposeMaterialRequestInput.model_validate(
		{"lines": [{"item": code, "quantity": 10} for code in codes], **extra}
	)


def placed(draft: Any) -> dict[str, str]:
	return {row["item_code"]: row["warehouse"] for row in draft.values["items"]}


def test_a_request_for_an_item_with_no_default_takes_the_companys_default(
	request_tool: types.ModuleType,
) -> None:
	draft = request_tool.build_material_request(request("FAS-M20-60", "OAK-BOARD-25"), ctx())
	assert placed(draft) == {"FAS-M20-60": STORE, "OAK-BOARD-25": STORES}
	assert draft.assumptions[-2:] == [
		f"For {STORE}, the item's default warehouse: FAS-M20-60.",
		f"For {STORES}, the company's default warehouse: OAK-BOARD-25.",
	]
	assert ("Warehouse", STORES) in draft.links


def test_a_project_without_a_site_store_says_why_the_companys_default_was_used(
	request_tool: types.ModuleType,
) -> None:
	draft = request_tool.build_material_request(request("OAK-BOARD-25", project="Harbour"), ctx())
	assert placed(draft) == {"OAK-BOARD-25": STORES}
	assert draft.assumptions[-1] == (
		f"For {STORES}, the company's default warehouse (Harbour Warehouse has no stock transfers to a "
		"site store)."
	)


def test_a_projects_site_store_still_comes_before_the_companys_default(
	request_tool: types.ModuleType,
) -> None:
	request_tool.reads["store"] = YARD
	draft = request_tool.build_material_request(request("OAK-BOARD-25", project="Harbour"), ctx())
	assert placed(draft) == {"OAK-BOARD-25": YARD}


def test_an_item_warehouse_of_another_company_is_passed_over(request_tool: types.ModuleType) -> None:
	draft = request_tool.build_material_request(request("PLY-17", "PINE-50"), ctx())
	assert placed(draft) == {"PLY-17": STORES, "PINE-50": YARD}
	assert draft.assumptions[-2:] == [
		f"For {STORES}, the company's default warehouse: PLY-17.",
		f"For {YARD}, the item's default warehouse: PINE-50.",
	]


@pytest.mark.parametrize("code", ["OAK-BOARD-25", "FAS-M20-60"])
def test_a_transfer_never_goes_back_to_the_warehouse_it_comes_from(
	request_tool: types.ModuleType, code: str
) -> None:
	source = ITEMS[code]["default_warehouse"] or STORES
	with pytest.raises(ToolError, match="Ask the user which warehouse the stock goes to") as raised:
		request_tool.build_material_request(request(code, purpose="transfer", from_warehouse=source), ctx())
	assert raised.value.summary == (
		f"Could not prepare a material request: {source} is both source and target"
	)


@pytest.mark.parametrize("default", [None, "All Warehouses - TRS", "Old Shed - TRS", "Stores - OTH"])
def test_with_no_warehouse_a_request_can_use_the_model_is_told_to_ask(
	request_tool: types.ModuleType, default: str | None
) -> None:
	request_tool.reads["company_default"] = default
	with pytest.raises(ToolError, match="Ask the user which warehouse it is for") as raised:
		request_tool.build_material_request(request("OAK-BOARD-25"), ctx())
	assert raised.value.summary == "Could not prepare a material request: no warehouse for OAK-BOARD-25"
	assert "call again with that warehouse" in str(raised.value)


@pytest.mark.parametrize(
	("field", "extra"),
	[("warehouse", {}), ("from_warehouse", {"purpose": "transfer"})],
)
@pytest.mark.parametrize(
	("name", "words", "summary"),
	[
		(
			"Stores - OTH",
			f"belongs to {OTHER}, not {COMPANY}, so this request cannot use it",
			f"Could not prepare a material request: Stores - OTH is not a warehouse of {COMPANY}",
		),
		(
			"All Warehouses - TRS",
			"is a group of warehouses",
			"Could not prepare a material request: All Warehouses - TRS is a group of warehouses",
		),
		("Old Shed - TRS", "is disabled", "Could not prepare a material request: Old Shed - TRS is disabled"),
	],
)
def test_a_named_warehouse_that_cannot_take_the_request_is_refused(
	request_tool: types.ModuleType, field: str, extra: dict[str, Any], name: str, words: str, summary: str
) -> None:
	with pytest.raises(ToolError, match=words) as raised:
		request_tool.build_material_request(request("FAS-M20-60", **{field: name}, **extra), ctx())
	assert raised.value.summary == summary


def test_named_warehouses_are_looked_for_in_the_requests_company(request_tool: types.ModuleType) -> None:
	draft = request_tool.build_material_request(
		request("FAS-M20-60", purpose="transfer", warehouse=YARD, from_warehouse=STORES), ctx()
	)
	assert placed(draft) == {"FAS-M20-60": YARD}
	assert draft.values["set_from_warehouse"] == STORES
	assert request_tool.within == [{"company": COMPANY}, {"company": COMPANY}]


# The reorder note


def reorder_item(levels: dict[str, float]) -> dict[str, Any]:
	first = next(iter(levels), None)
	return {
		"name": "FAS-M20-60",
		"item_name": "M20 bolt",
		"stock_uom": "Nos",
		"reorder_warehouse": first,
		"reorder_levels": levels,
	}


@pytest.fixture
def bins(stub: types.ModuleType) -> types.ModuleType:
	"""`writes` reading projected stock per warehouse from `module.bins`, recording each read."""
	module = writes()
	stub.permitted = {"Bin"}
	module.bins = {STORE: (180.0, 180.0), YARD: (40.0, 40.0)}
	module.read_at = []

	def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
		assert doctype == "Bin"
		warehouse = kwargs["filters"]["warehouse"]
		module.read_at.append(warehouse)
		if warehouse not in module.bins:
			return []
		actual, projected = module.bins[warehouse]
		return [{"actual_qty": actual, "projected_qty": projected}]

	stub.get_list = get_list
	return module


def test_the_reorder_note_is_given_for_the_warehouse_the_level_is_kept_for(bins: types.ModuleType) -> None:
	warning, note = bins.reorder_check(reorder_item({STORE: 200}), 2000, "This order", STORE)
	assert warning is None
	assert note == (
		"M20 bolt (FAS-M20-60) is below its reorder level. This order brings projected stock from 180 to "
		"2,180, above the reorder level of 200."
	)
	assert bins.read_at == [STORE]


def test_no_reorder_note_when_the_order_delivers_elsewhere(bins: types.ModuleType) -> None:
	assert bins.reorder_check(reorder_item({STORE: 200}), 2000, "This order", YARD) == (None, None)
	assert bins.reorder_check(reorder_item({STORE: 200}), 2000, "This order", None) == (None, None)
	assert bins.read_at == []


def test_the_reorder_note_uses_the_level_of_a_non_default_delivery_warehouse(bins: types.ModuleType) -> None:
	item = reorder_item({STORE: 200, YARD: 100})
	warning, note = bins.reorder_check(item, 30, "This request", YARD)
	assert note is None
	assert warning == (
		"M20 bolt (FAS-M20-60) is below its reorder level: 40 on hand, 40 projected. This request brings it "
		"only to 70, still below the level of 100."
	)
	assert bins.read_at == [YARD]


def test_item_details_read_every_default_and_reorder_rule(stub: types.ModuleType) -> None:
	# More reorder rules than the old joined read's limit (8 rows an item) let through.
	module = writes()
	yards = [f"Yard {n} - TRS" for n in range(12)]
	reads: list[tuple[str, dict[str, Any]]] = []

	def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
		reads.append((doctype, kwargs))
		if doctype == "Item":
			return [{"name": "FAS-M20-60", "item_name": "M20 bolt", "stock_uom": "Nos"}]
		item = {"parenttype": "Item", "parentfield": "item_defaults"}
		if doctype == "Item Default":
			rows = [
				# A brand and an item group named like the item keep defaults in the same table, and
				# come first here, so taking them would replace the item's own default.
				{
					"parenttype": "Brand",
					"parentfield": "brand_defaults",
					"parent": "FAS-M20-60",
					"company": COMPANY,
					"default_warehouse": "Finished Goods - TRS",
				},
				{
					"parenttype": "Item Group",
					"parentfield": "item_group_defaults",
					"parent": "FAS-M20-60",
					"company": COMPANY,
					"default_warehouse": "Finished Goods - TRS",
				},
				{**item, "parent": "FAS-M20-60", "company": OTHER, "default_warehouse": "Stores - OTH"},
				{**item, "parent": "FAS-M20-60", "company": COMPANY, "default_warehouse": STORE},
			]
		else:
			assert doctype == "Item Reorder"
			rows = [
				{
					"parenttype": "Item",
					"parentfield": "reorder_levels",
					"parent": "FAS-M20-60",
					"warehouse": warehouse,
					"warehouse_reorder_level": 10 * n,
				}
				for n, warehouse in enumerate([STORE, *yards], start=1)
			]
		# Applied as the database would apply them, the brand's and item group's rows drop out.
		return [
			row
			for row in rows
			if all(row.get(key) == value for key, value in kwargs["filters"].items() if key != "parent")
		]

	stub.get_list = get_list
	details = module.item_details(["FAS-M20-60"], COMPANY)["FAS-M20-60"]
	assert details["default_warehouse"] == STORE
	assert details["reorder_warehouse"] == STORE
	assert len(details["reorder_levels"]) == 13
	assert details["reorder_levels"][yards[-1]] == 130
	assert "reorder_level" not in details
	filters = {doctype: kwargs["filters"] for doctype, kwargs in reads}
	assert filters["Item Default"]["parenttype"] == filters["Item Reorder"]["parenttype"] == "Item"
	assert filters["Item Default"]["parentfield"] == "item_defaults"
	assert filters["Item Reorder"]["parentfield"] == "reorder_levels"
	# The child reads are not limited, so none can drop a row.
	assert all("limit" not in kwargs for doctype, kwargs in reads if doctype != "Item")
