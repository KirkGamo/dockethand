"""The record types allowlist has no Allow submit tick, and the patch that drops its old column
(`dockethand.patches.drop_allow_submit`) runs against a stand-in for the frappe names it uses."""

import importlib
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "dockethand"
CHILD = ROOT / "dockethand" / "doctype" / "dockethand_allowed_doctype" / "dockethand_allowed_doctype.json"
SETTINGS = ROOT / "dockethand" / "doctype" / "dockethand_settings" / "dockethand_settings.json"
PATCH = "dockethand.patches.drop_allow_submit"
CACHE_KEY = "table_columns::tabDockethand Allowed DocType"


class FakeTable:
	"""The child table's columns as the database has them, the cached list, and the calls made."""

	def __init__(self, columns: list[str]) -> None:
		self.columns = list(columns)
		self.cached: list[str] | None = None
		self.calls: list[str] = []


def _run(monkeypatch: pytest.MonkeyPatch, table: FakeTable) -> None:
	fake = types.ModuleType("frappe")

	def delete_value(key: str) -> None:
		table.calls.append(f"forget {key}")
		if key == CACHE_KEY:
			table.cached = None

	def has_column(doctype: str, column: str) -> bool:
		assert doctype == "Dockethand Allowed DocType"
		if table.cached is None:
			table.cached = list(table.columns)
		return column in table.cached

	def drop_columns(doctype: str, columns: list[str]) -> None:
		assert doctype == "Dockethand Allowed DocType"
		table.calls.append(f"drop {columns}")
		for column in columns:
			# MariaDB refuses to drop a column that is not there.
			table.columns.remove(column)

	fake.client_cache = types.SimpleNamespace(delete_value=delete_value)
	fake.db = types.SimpleNamespace(has_column=has_column, drop_columns=drop_columns)
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.delitem(sys.modules, PATCH, raising=False)
	importlib.import_module(PATCH).execute()


def test_the_patch_drops_the_leftover_column(monkeypatch: pytest.MonkeyPatch):
	table = FakeTable(["name", "document_type", "allow_create", "allow_update", "allow_submit"])
	_run(monkeypatch, table)
	assert table.columns == ["name", "document_type", "allow_create", "allow_update"]
	assert table.calls == [f"forget {CACHE_KEY}", "drop ['allow_submit']", f"forget {CACHE_KEY}"]


def test_the_patch_does_nothing_on_a_table_without_the_column(monkeypatch: pytest.MonkeyPatch):
	table = FakeTable(["name", "document_type", "allow_create", "allow_update"])
	_run(monkeypatch, table)
	assert table.columns == ["name", "document_type", "allow_create", "allow_update"]
	assert table.calls == [f"forget {CACHE_KEY}"]


def test_a_second_run_changes_nothing(monkeypatch: pytest.MonkeyPatch):
	table = FakeTable(["name", "document_type", "allow_submit"])
	_run(monkeypatch, table)
	_run(monkeypatch, table)
	assert table.columns == ["name", "document_type"]
	assert table.calls.count("drop ['allow_submit']") == 1


def test_a_stale_cached_column_list_does_not_hide_the_column(monkeypatch: pytest.MonkeyPatch):
	table = FakeTable(["name", "allow_submit"])
	table.cached = ["name"]
	_run(monkeypatch, table)
	assert table.columns == ["name"]


def test_the_patch_is_registered_after_the_model_sync():
	patches = (ROOT / "patches.txt").read_text(encoding="utf-8")
	assert patches.index("[post_model_sync]") < patches.index(PATCH)


def test_the_allowlist_offers_no_allow_submit_tick():
	child = json.loads(CHILD.read_text(encoding="utf-8"))
	fieldnames = [field["fieldname"] for field in child["fields"]]
	assert fieldnames == ["document_type", "allow_create", "allow_update"]
	assert child["field_order"] == fieldnames


def test_the_form_says_dockethand_never_submits_and_when_it_deletes():
	settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
	(section,) = [field for field in settings["fields"] if field["fieldname"] == "allowlist_section"]
	assert section["description"].endswith(
		"Dockethand never submits or cancels a document. It deletes only a record it created, and only "
		"when you discard it unchanged."
	)
