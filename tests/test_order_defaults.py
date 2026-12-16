"""Defaults a purchase order or quotation fills in on a plain ERPNext site: the warehouse when an item
has none, a warehouse the user named, the note when no tax applies, and the words for every source of a
rate. Run against the stand-in `frappe` from test_writes_stubbed."""

import types
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest

from dockethand.agent.tooling import ToolError
from tests.test_writes_stubbed import ctx, fake_frappe, writes

COMPANY = "Tasman Ridge Structures Ltd"
SUPPLIER = "Pacific Fasteners Ltd"
STORE = "Consumables Store - TRS"
STORES = "Stores - TRS"
YARD = "Raw Steel Yard - TRS"
TEMPLATE = "NZ GST 15% - TRS"


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	yield from fake_frappe(monkeypatch)


def item(code: str, warehouse: str | None = None, *, stock: bool = True) -> dict[str, Any]:
	return {
		"name": code,
		"item_name": code,
		"description": code,
		"stock_uom": "Nos",
		"lead_time_days": 2,
		"is_stock_item": stock,
		"is_purchase_item": True,
		"is_sales_item": True,
		"default_warehouse": warehouse,
		"default_supplier": SUPPLIER,
		"buying_cost_center": None,
		"selling_cost_center": None,
		"reorder_warehouse": None,
	}


ITEMS = {
	"FAS-M20-60": item("FAS-M20-60", STORE),
	"FAS-M16-50": item("FAS-M16-50", STORE),
	"OAK-BOARD-25": item("OAK-BOARD-25"),
	"PLY-17": item("PLY-17"),
	"FREIGHT": item("FREIGHT", stock=False),
	"PINE-50": item("PINE-50", "Stores - OTH"),
}


@pytest.fixture
def order_tool(stub: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
	"""`build_purchase_order` with the reads it makes replaced. Per test, `module.reads` sets the
	warehouses on record (name -> company, is_group, disabled), the supplier's earlier order lines,
	the company's default warehouse and the tax template."""
	module = writes()
	module.reads = {
		"warehouses": {
			STORE: (COMPANY, 0, 0),
			STORES: (COMPANY, 0, 0),
			YARD: (COMPANY, 0, 0),
			"All Warehouses - TRS": (COMPANY, 1, 0),
			"Old Shed - TRS": (COMPANY, 0, 1),
			"Stores - OTH": ("Other Co Ltd", 0, 0),
		},
		"orders": [],
		"company_default": STORES,
		"template": TEMPLATE,
	}
	stub.permitted = {"Purchase Order", "Quotation"}
	monkeypatch.setattr(module, "require", lambda *doctypes: None)
	monkeypatch.setattr(module, "unreadable", lambda doctype: None)
	monkeypatch.setattr(module, "site_today", lambda now: date(2026, 12, 10))

	module.within = []
	module.reorder_at = []

	def find_record(
		doctype: str, text: str, fields: list[str] | None = None, within: dict[str, Any] | None = None
	) -> dict[str, Any]:
		if doctype == "Warehouse":
			module.within.append(within)
			if text not in module.reads["warehouses"]:
				raise ToolError(f"No Warehouse has an ID or name containing {text!r}.")
			company, group, disabled = module.reads["warehouses"][text]
			return {"name": text, "company": company, "is_group": group, "disabled": disabled}
		return {"name": text}

	monkeypatch.setattr(module, "find_record", find_record)
	monkeypatch.setattr(
		module, "resolve_items", lambda texts, company, hints, assumptions: [ITEMS[text] for text in texts]
	)
	monkeypatch.setattr(module, "recent_orders", lambda code, supplier: None)
	monkeypatch.setattr(
		module, "price_list_rate", lambda code, unit, price_list, today, party: (3.12, SUPPLIER)
	)
	monkeypatch.setattr(
		module,
		"reorder_check",
		lambda item, quantity, this, warehouse: (
			module.reorder_at.append((item["name"], warehouse)) or (None, None)
		),
	)
	monkeypatch.setattr(module, "default_tax_template", lambda master, company: module.reads["template"])
	stub.db.get_value = lambda doctype, name, field: None
	stub.db.get_single_value = lambda doctype, field: "Standard Buying"
	stub.get_cached_value = lambda doctype, name, field: module.reads["company_default"]

	def get_list(doctype: str, **kwargs: Any) -> list[dict[str, Any]]:
		if doctype == "Warehouse":
			name = kwargs["filters"]["name"]
			if name not in module.reads["warehouses"]:
				return []
			company, group, disabled = module.reads["warehouses"][name]
			return [{"name": name, "company": company, "is_group": group, "disabled": disabled}]
		if doctype == "Purchase Order":
			return module.reads["orders"]
		raise AssertionError(f"unexpected read of {doctype}")

	stub.get_list = get_list
	return module


def order(*lines: str, warehouse: str | None = None) -> Any:
	from dockethand.tools.inputs import ProposePurchaseOrderInput

	return ProposePurchaseOrderInput.model_validate(
		{
			"supplier": SUPPLIER,
			"lines": [{"item": code, "quantity": 10} for code in lines],
			**({"warehouse": warehouse} if warehouse else {}),
		}
	)


def warehouses(draft: Any) -> dict[str, str | None]:
	return {row["item_code"]: row.get("warehouse") for row in draft.values["items"]}


def delivered(draft: Any) -> list[str]:
	return [line for line in draft.assumptions if line.startswith("Delivered")]


def test_an_item_with_a_default_warehouse_keeps_the_demo_docket(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("FAS-M20-60"), ctx())
	assert warehouses(draft) == {"FAS-M20-60": STORE}
	assert draft.assumptions[-2:] == [
		f"Delivered to {STORE}, the item's default warehouse.",
		f"Tax from the company's default template, {TEMPLATE}.",
	]
	assert not any(line.startswith("No tax") for line in draft.assumptions)


def test_no_default_warehouse_takes_the_one_on_the_suppliers_last_order(
	order_tool: types.ModuleType,
) -> None:
	order_tool.reads["orders"] = [
		{"name": "PUR-ORD-2026-00031", "item_code": "OAK-BOARD-25", "warehouse": "Old Shed - TRS"},
		{"name": "PUR-ORD-2026-00031", "item_code": "PLY-17", "warehouse": STORES},
		{"name": "PUR-ORD-2026-00012", "item_code": "OAK-BOARD-25", "warehouse": YARD},
	]
	draft = order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	# The newest order's warehouse is disabled now, so the next order's is used.
	assert warehouses(draft) == {"OAK-BOARD-25": YARD}
	assert delivered(draft) == [
		f"Delivered to {YARD}, the warehouse on the last order from {SUPPLIER} (PUR-ORD-2026-00012)."
	]
	assert ("Warehouse", YARD) in draft.links


def test_then_the_companys_default_warehouse(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	assert warehouses(draft) == {"OAK-BOARD-25": STORES}
	assert delivered(draft) == [f"Delivered to {STORES}, the company's default warehouse."]


def test_an_item_default_of_another_company_is_passed_over(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("PINE-50"), ctx())
	assert warehouses(draft) == {"PINE-50": STORES}
	assert delivered(draft) == [f"Delivered to {STORES}, the company's default warehouse."]


def test_each_way_a_line_was_placed_is_said_with_its_items(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("FAS-M20-60", "OAK-BOARD-25", "PLY-17", "FREIGHT"), ctx())
	assert warehouses(draft) == {
		"FAS-M20-60": STORE,
		"OAK-BOARD-25": STORES,
		"PLY-17": STORES,
		"FREIGHT": None,
	}
	assert delivered(draft) == [
		f"Delivered to {STORE}, the item's default warehouse: FAS-M20-60.",
		f"Delivered to {STORES}, the company's default warehouse: OAK-BOARD-25, PLY-17.",
	]


def test_several_items_at_their_own_defaults_among_other_sources_read_each_items(
	order_tool: types.ModuleType,
) -> None:
	draft = order_tool.build_purchase_order(order("FAS-M20-60", "FAS-M16-50", "OAK-BOARD-25"), ctx())
	assert delivered(draft) == [
		f"Delivered to {STORE}, each item's default warehouse: FAS-M20-60, FAS-M16-50.",
		f"Delivered to {STORES}, the company's default warehouse: OAK-BOARD-25.",
	]


def test_several_items_all_at_their_defaults_keep_the_one_sentence(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("FAS-M20-60", "FAS-M16-50"), ctx())
	assert delivered(draft) == [f"Delivered to {STORE}, each item's default warehouse."]


def test_with_no_warehouse_anywhere_the_model_is_told_to_ask(order_tool: types.ModuleType) -> None:
	order_tool.reads["company_default"] = None
	with pytest.raises(ToolError, match="Ask the user which warehouse") as raised:
		order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	assert raised.value.summary == "Could not prepare a purchase order: no warehouse for OAK-BOARD-25"
	assert "call again with that warehouse" in str(raised.value)


def test_a_company_default_that_cannot_take_stock_is_not_used(order_tool: types.ModuleType) -> None:
	order_tool.reads["company_default"] = "All Warehouses - TRS"
	with pytest.raises(ToolError, match="neither does Tasman Ridge Structures Ltd's default"):
		order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())


def test_the_refusal_never_says_an_order_named_no_warehouse_when_it_did(
	order_tool: types.ModuleType,
) -> None:
	# The earlier order's warehouse is disabled now: it gave one, just not one this order can use.
	order_tool.reads["company_default"] = None
	order_tool.reads["orders"] = [
		{"name": "PUR-ORD-2026-00031", "item_code": "OAK-BOARD-25", "warehouse": "Old Shed - TRS"}
	]
	with pytest.raises(ToolError) as raised:
		order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	assert f"no earlier order from {SUPPLIER} gives a warehouse this order can use" in str(raised.value)
	assert "names one" not in str(raised.value)


def test_an_unreadable_purchase_order_history_goes_straight_to_the_company_default(
	order_tool: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	order_tool.reads["orders"] = [
		{"name": "PUR-ORD-2026-00012", "item_code": "OAK-BOARD-25", "warehouse": YARD}
	]
	monkeypatch.setattr(
		order_tool, "unreadable", lambda doctype: "no permission" if doctype == "Purchase Order" else None
	)
	draft = order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	assert warehouses(draft) == {"OAK-BOARD-25": STORES}


def test_a_warehouse_the_user_named_is_used_for_every_stock_line_and_not_assumed(
	order_tool: types.ModuleType,
) -> None:
	draft = order_tool.build_purchase_order(
		order("FAS-M20-60", "OAK-BOARD-25", "FREIGHT", warehouse=YARD), ctx()
	)
	assert warehouses(draft) == {"FAS-M20-60": YARD, "OAK-BOARD-25": YARD, "FREIGHT": None}
	assert delivered(draft) == []


def test_a_named_warehouse_is_looked_for_in_the_orders_company(order_tool: types.ModuleType) -> None:
	order_tool.build_purchase_order(order("FAS-M20-60", warehouse=YARD), ctx())
	assert order_tool.within == [{"company": COMPANY}]


def test_the_reorder_check_is_made_where_each_line_is_delivered(order_tool: types.ModuleType) -> None:
	order_tool.build_purchase_order(order("FAS-M20-60", "OAK-BOARD-25", "FREIGHT"), ctx())
	order_tool.build_purchase_order(order("FAS-M20-60", warehouse=YARD), ctx())
	assert order_tool.reorder_at == [
		("FAS-M20-60", STORE),
		("OAK-BOARD-25", STORES),
		("FREIGHT", None),
		("FAS-M20-60", YARD),
	]


def test_a_named_warehouse_on_an_order_with_no_stock_lines_is_checked_but_not_used(
	order_tool: types.ModuleType,
) -> None:
	draft = order_tool.build_purchase_order(order("FREIGHT", warehouse=YARD), ctx())
	assert warehouses(draft) == {"FREIGHT": None}
	assert delivered(draft) == []
	assert ("Warehouse", YARD) not in draft.links
	with pytest.raises(ToolError, match="is a group of warehouses"):
		order_tool.build_purchase_order(order("FREIGHT", warehouse="All Warehouses - TRS"), ctx())


def test_a_named_warehouse_when_dockethand_may_not_read_warehouses_is_refused_by_the_settings(
	order_tool: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	import dockethand.tools.base as base

	# The stand-in settings allow no Warehouse; only that check runs for real.
	monkeypatch.setattr(
		order_tool, "require", lambda *doctypes: base.require(*doctypes) if "Warehouse" in doctypes else None
	)
	with pytest.raises(ToolError, match="not a record type Dockethand can read") as raised:
		order_tool.build_purchase_order(order("FAS-M20-60", warehouse=YARD), ctx())
	assert raised.value.refusal == "allowlist"


@pytest.mark.parametrize(
	("named", "words", "summary"),
	[
		(
			"Stores - OTH",
			"belongs to Other Co Ltd, not Tasman Ridge Structures Ltd",
			"Could not prepare a purchase order: Stores - OTH is not a warehouse of Tasman Ridge Structures Ltd",
		),
		(
			"All Warehouses - TRS",
			"is a group of warehouses",
			"Could not prepare a purchase order: All Warehouses - TRS is a group of warehouses",
		),
		(
			"Old Shed - TRS",
			"is disabled",
			"Could not prepare a purchase order: Old Shed - TRS is disabled",
		),
	],
)
def test_a_named_warehouse_that_cannot_take_the_order_is_refused_not_replaced(
	order_tool: types.ModuleType, named: str, words: str, summary: str
) -> None:
	with pytest.raises(ToolError, match=words) as raised:
		order_tool.build_purchase_order(order("OAK-BOARD-25", warehouse=named), ctx())
	assert raised.value.summary == summary


def test_a_named_warehouse_that_is_not_found_is_refused(order_tool: types.ModuleType) -> None:
	with pytest.raises(ToolError, match="No Warehouse"):
		order_tool.build_purchase_order(order("FAS-M20-60", warehouse="Nowhere"), ctx())


def test_an_order_without_a_tax_template_says_no_tax_was_added(order_tool: types.ModuleType) -> None:
	order_tool.reads["template"] = None
	draft = order_tool.build_purchase_order(order("FAS-M20-60"), ctx())
	assert draft.assumptions[-1] == f"No tax added: {COMPANY} has no default purchase tax template."
	assert "taxes_and_charges" not in draft.values
	assert draft.taxes is None


def test_a_quotation_without_a_tax_template_says_no_tax_was_added(
	order_tool: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
	from dockethand.tools.inputs import ProposeQuotationInput

	order_tool.reads["template"] = None
	quote = ProposeQuotationInput.model_validate(
		{
			"customer": "Coastal Developments Ltd",
			"lines": [{"item": "FAS-M20-60", "quantity": 4}],
			"valid_days": 30,
		}
	)
	draft = order_tool.build_quotation(quote, ctx())
	assert draft.assumptions == [
		"Valid for 30 days from today.",
		f"No tax added: {COMPANY} has no default sales tax template.",
	]
	order_tool.reads["template"] = "NZ GST 15% Sales - TRS"
	draft = order_tool.build_quotation(quote, ctx())
	assert draft.assumptions[-1] == "Tax from the company's default template, NZ GST 15% Sales - TRS."


class Line(types.SimpleNamespace):
	def get(self, key: str, default: Any = None) -> Any:
		return getattr(self, key, default)


TODAY = date(2026, 12, 10)


@pytest.mark.parametrize(
	("source", "expected"),
	[
		(("given", 49.0), "Rate $49.00 for OAK-BOARD-25 as asked."),
		(
			("party_price", 49.0, "Standard Buying", SUPPLIER),
			f"Rate $49.00 for OAK-BOARD-25 from {SUPPLIER}'s price in the Standard Buying price list.",
		),
		(
			("list_price", 49.0, "Standard Buying", SUPPLIER),
			"Rate $49.00 for OAK-BOARD-25 from the Standard Buying price list, not a price of "
			f"{SUPPLIER}'s own.",
		),
		(
			("list_price", 49.0, "Standard Selling"),
			"Rate $49.00 for OAK-BOARD-25 from the Standard Selling price list.",
		),
		(
			("last_order", 49.0, None, SUPPLIER, "PUR-ORD-2026-00012", date(2026, 11, 26)),
			f"Rate $49.00 for OAK-BOARD-25 at the price on the last order from {SUPPLIER} "
			"(PUR-ORD-2026-00012, 26 Nov).",
		),
	],
)
def test_every_source_of_a_rate_reads_as_a_sentence(
	stub: types.ModuleType, source: tuple[Any, ...], expected: str
) -> None:
	module = writes()
	row = Line(item_code="OAK-BOARD-25", uom="Nos", rate=49.0)
	assert module.rate_assumption(module.RateSource(*source), row, "NZD", TODAY) == expected


def test_a_last_order_rate_that_erpnext_changed_reads_as_a_sentence(stub: types.ModuleType) -> None:
	module = writes()
	row = Line(item_code="OAK-BOARD-25", uom="Nos", rate=44.1, discount_percentage=10)
	source = module.RateSource("last_order", 49.0, None, SUPPLIER, "PUR-ORD-2026-00012", date(2026, 11, 26))
	assert module.rate_assumption(source, row, "NZD", TODAY) == (
		f"Rate $44.10 for OAK-BOARD-25: $49.00 at the price on the last order from {SUPPLIER} "
		"(PUR-ORD-2026-00012, 26 Nov), less 10% by ERPNext's pricing."
	)


class Meta:
	def __init__(self, fields: set[str]) -> None:
		self.fields = fields

	def has_field(self, name: str) -> bool:
		return name in self.fields


def test_the_docket_puts_rates_before_the_no_tax_note(order_tool: types.ModuleType) -> None:
	order_tool.reads["template"] = None
	draft = order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	row = Line(item_code="OAK-BOARD-25", item_name="Oak board", uom="Nos", qty=10, rate=3.12, amount=31.2)
	row.warehouse = STORES
	doc = Line(
		doctype="Purchase Order",
		currency="NZD",
		items=[row],
		taxes=[],
		net_total=31.2,
		grand_total=31.2,
		meta=Meta({"items", "grand_total"}),
	)
	docket = order_tool.preview(draft, doc, "0" * 64, TODAY)
	assert docket["assumptions"][-3:] == [
		f"Rate $3.12 for OAK-BOARD-25 from {SUPPLIER}'s price in the Standard Buying price list.",
		f"Delivered to {STORES}, the company's default warehouse.",
		f"No tax added: {COMPANY} has no default purchase tax template.",
	]
	assert [total["label"] for total in docket["totals"]] == ["Subtotal", "Total"]
	assert {"label": "Deliver to", "value": STORES, "type": "text"} in docket["fields"]


def test_the_docket_puts_rates_before_the_tax_line(order_tool: types.ModuleType) -> None:
	draft = order_tool.build_purchase_order(order("OAK-BOARD-25"), ctx())
	# Without a delivery line the tax line is the first of the closing lines the rates go before.
	draft.assumptions = [line for line in draft.assumptions if not line.startswith("Delivered")]
	row = Line(item_code="OAK-BOARD-25", item_name="Oak board", uom="Nos", qty=10, rate=3.12, amount=31.2)
	doc = Line(
		doctype="Purchase Order",
		currency="NZD",
		items=[row],
		taxes=[],
		net_total=31.2,
		grand_total=31.2,
		meta=Meta({"items", "grand_total"}),
	)
	docket = order_tool.preview(draft, doc, "0" * 64, TODAY)
	assert docket["assumptions"][-2:] == [
		f"Rate $3.12 for OAK-BOARD-25 from {SUPPLIER}'s price in the Standard Buying price list.",
		f"Tax from the company's default template, {TEMPLATE}.",
	]


def test_the_purchase_order_input_takes_an_optional_warehouse() -> None:
	from dockethand.tools.inputs import ProposePurchaseOrderInput

	schema = ProposePurchaseOrderInput.model_json_schema()
	assert "warehouse" in schema["properties"]
	assert "warehouse" not in schema.get("required", [])
