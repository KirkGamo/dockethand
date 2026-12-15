"""`dockethand.install` against a stand-in for the frappe names it uses."""

import importlib
import sys
import types
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from dockethand import hooks

SETTINGS_MODULE = "frappe.core.doctype.system_settings.system_settings"
SWITCH_OFF = "dockethand.install.switch_off_frappe_mcp"
# The real name in dockethand.settings, which needs Frappe to import.
ALLOWLISTS_SEEDED = "dockethand_allowlists_seeded"


class FakeSite:
	"""System Settings as stored in Singles, and what was written to it."""

	def __init__(self, stored: dict[str, Any], has_field: bool = True) -> None:
		self.stored = stored
		self.has_field = has_field
		self.writes: list[tuple[str, str, Any]] = []
		self.cache_cleared = 0
		# Site defaults as (parent, key) -> value, and the calls in the order they were made.
		self.defaults: dict[tuple[str, str], str] = {}
		self.calls: list[str] = []
		# When the marker and the Dockethand Module Def were created, if they exist.
		self.created: dict[str, datetime] = {}


@pytest.fixture
def install(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[types.ModuleType, FakeSite]]:
	site = FakeSite({})
	fake = types.ModuleType("frappe")

	def get_meta(doctype: str) -> types.SimpleNamespace:
		assert doctype == "System Settings"
		return types.SimpleNamespace(has_field=lambda field: site.has_field and field == "enable_mcp")

	def get_singles_dict(doctype: str) -> dict[str, Any]:
		assert doctype == "System Settings"
		return dict(site.stored)

	def set_single_value(doctype: str, field: str, value: Any) -> None:
		site.writes.append((doctype, field, value))
		site.stored[field] = str(value)

	def clear_cache() -> None:
		site.cache_cleared += 1

	def clear_default(key: str, parent: str) -> None:
		site.calls.append(f"clear_default {parent} {key}")
		site.defaults.pop((parent, key), None)

	def ensure_defaults() -> None:
		# The real one adds the allowlists only while the marker is absent, then sets it.
		seeded = ("__default", ALLOWLISTS_SEEDED) in site.defaults
		site.calls.append("ensure_defaults" + (" (allowlists already seeded)" if seeded else ""))
		site.defaults["__default", ALLOWLISTS_SEEDED] = "1"

	def get_value(doctype: str, filters: Any, fieldname: str) -> datetime | None:
		assert fieldname == "creation"
		if doctype == "DefaultValue":
			assert filters == {"parent": "__default", "defkey": ALLOWLISTS_SEEDED}
			if ("__default", ALLOWLISTS_SEEDED) not in site.defaults:
				return None
			return site.created.get("marker")
		assert (doctype, filters) == ("Module Def", "Dockethand")
		return site.created.get("module")

	fake.get_meta = get_meta
	fake.db = types.SimpleNamespace(
		get_singles_dict=get_singles_dict, set_single_value=set_single_value, get_value=get_value
	)
	settings_module = types.ModuleType(SETTINGS_MODULE)
	settings_module.clear_system_settings_cache = clear_cache
	defaults_module = types.ModuleType("frappe.defaults")
	defaults_module.clear_default = clear_default
	dockethand_settings = types.ModuleType("dockethand.settings")
	dockethand_settings.ALLOWLISTS_SEEDED = ALLOWLISTS_SEEDED
	dockethand_settings.ensure_defaults = ensure_defaults
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.setitem(sys.modules, "frappe.defaults", defaults_module)
	monkeypatch.setitem(sys.modules, "dockethand.settings", dockethand_settings)
	parts = SETTINGS_MODULE.split(".")
	for depth in range(2, len(parts)):
		monkeypatch.setitem(sys.modules, ".".join(parts[:depth]), types.ModuleType(".".join(parts[:depth])))
	monkeypatch.setitem(sys.modules, SETTINGS_MODULE, settings_module)
	monkeypatch.delitem(sys.modules, "dockethand.install", raising=False)
	module = importlib.import_module("dockethand.install")
	yield module, site
	sys.modules.pop("dockethand.install", None)


def test_an_install_with_frappe_mcp_on_switches_it_off_and_says_so(
	install: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = install
	site.stored.update({"enable_mcp": "1", "time_zone": "Pacific/Auckland"})
	module.switch_off_frappe_mcp()
	assert site.writes == [("System Settings", "enable_mcp", 0)]
	assert site.cache_cleared == 1
	out = capsys.readouterr().out
	assert out == module.FRAPPE_MCP_OFF_MESSAGE + "\n"
	assert "Enable MCP" in out and "docs/mcp.md" in out


def test_no_stored_value_counts_as_on_because_the_field_defaults_to_on(
	install: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = install
	module.switch_off_frappe_mcp()
	assert site.writes == [("System Settings", "enable_mcp", 0)]
	assert capsys.readouterr().out == module.FRAPPE_MCP_OFF_MESSAGE + "\n"


def test_already_off_writes_nothing_and_says_nothing(
	install: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = install
	site.stored["enable_mcp"] = "0"
	module.switch_off_frappe_mcp()
	module.switch_off_frappe_mcp()
	assert site.writes == []
	assert site.cache_cleared == 0
	assert capsys.readouterr().out == ""


def test_a_second_run_after_switching_off_writes_nothing(
	install: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = install
	site.stored["enable_mcp"] = "1"
	module.switch_off_frappe_mcp()
	module.switch_off_frappe_mcp()
	assert len(site.writes) == 1
	assert capsys.readouterr().out.count(module.FRAPPE_MCP_OFF_MESSAGE) == 1


def test_a_frappe_without_the_field_is_left_alone(
	install: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = install
	site.has_field = False
	site.stored["enable_mcp"] = "1"
	module.switch_off_frappe_mcp()
	assert site.writes == []
	assert capsys.readouterr().out == ""


def _registered(hook: object) -> list[str]:
	return [hook] if isinstance(hook, str) else list(hook)


def test_install_hook_registers_the_switch_and_nothing_runs_it_again() -> None:
	assert _registered(hooks.after_install) == [
		"dockethand.install.fill_in_settings",
		SWITCH_OFF,
		"dockethand.usage_workspace.ensure_usage_workspace",
	]
	for name in ("after_migrate", "before_migrate", "after_sync", "after_app_install"):
		assert SWITCH_OFF not in _registered(getattr(hooks, name, []))
	# An administrator who turns it back on is not overruled on save or by a patch.
	assert "System Settings" not in getattr(hooks, "doc_events", {})
	patches = Path(__file__).resolve().parent.parent / "dockethand" / "patches.txt"
	assert "mcp" not in patches.read_text(encoding="utf-8")


def test_an_install_adds_the_allowlists_even_when_an_old_marker_was_left_behind(
	install: tuple[types.ModuleType, FakeSite],
) -> None:
	module, site = install
	# Left by an uninstall of a release that did not clear it, before this install made the module.
	site.defaults["__default", ALLOWLISTS_SEEDED] = "1"
	site.created = {"marker": datetime(2026, 12, 1, 9), "module": datetime(2026, 12, 16, 9)}
	module.fill_in_settings()
	assert site.calls == [f"clear_default __default {ALLOWLISTS_SEEDED}", "ensure_defaults"]
	assert site.defaults == {("__default", ALLOWLISTS_SEEDED): "1"}


def test_install_force_on_a_site_with_the_app_keeps_the_marker_so_removed_rows_stay_removed(
	install: tuple[types.ModuleType, FakeSite],
) -> None:
	module, site = install
	# Set by this install's first run, after Frappe made the module; --force keeps the module.
	site.defaults["__default", ALLOWLISTS_SEEDED] = "1"
	site.created = {"module": datetime(2026, 12, 1, 9), "marker": datetime(2026, 12, 1, 9, 0, 5)}
	module.fill_in_settings()
	assert site.calls == ["ensure_defaults (allowlists already seeded)"]


def test_a_first_install_has_no_marker_to_clear(install: tuple[types.ModuleType, FakeSite]) -> None:
	module, site = install
	site.created = {"module": datetime(2026, 12, 16, 9)}
	module.fill_in_settings()
	assert site.calls == ["ensure_defaults"]


def test_a_marker_without_the_module_is_kept(install: tuple[types.ModuleType, FakeSite]) -> None:
	module, site = install
	site.defaults["__default", ALLOWLISTS_SEEDED] = "1"
	site.created = {"marker": datetime(2026, 12, 1, 9)}
	assert module.allowlists_marker_is_stale() is False


def test_migrate_keeps_the_marker_so_removed_allowlist_rows_stay_removed() -> None:
	assert _registered(hooks.after_migrate)[0] == "dockethand.settings.ensure_defaults"
	assert "dockethand.install.fill_in_settings" not in _registered(hooks.after_migrate)
