"""`dockethand.boot` against a stand-in for the frappe names it uses."""

import importlib
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

from dockethand import hooks


@pytest.fixture
def boot(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	fake = types.ModuleType("frappe")
	fake.workspaces = set()
	fake.db = types.SimpleNamespace(
		exists=lambda doctype, name: doctype == "Workspace" and name in fake.workspaces
	)
	fake.session = types.SimpleNamespace(user="accounts@example.com")
	fake.get_roles = lambda user: ["Accounts User", "All"]
	monkeypatch.setitem(sys.modules, "frappe", fake)
	for name in ("dockethand.boot", "dockethand.access", "dockethand.settings", "dockethand.demo.steps.site"):
		monkeypatch.delitem(sys.modules, name, raising=False)
	before = set(sys.modules)
	module = importlib.import_module("dockethand.boot")
	yield module
	# Modules imported against the stand-in must not outlive it.
	for name in set(sys.modules) - before:
		sys.modules.pop(name, None)


def _bootinfo() -> dict:
	[tile] = hooks.add_to_apps_screen
	return {
		"app_data": [
			{"app_name": "erpnext", "app_title": "ERPNext", "app_logo_url": "/assets/erpnext/logo.svg"},
			{"app_name": "dockethand", "app_title": tile["title"], "app_logo_url": tile["logo"]},
		]
	}


def test_a_demo_site_shows_the_app_as_home_with_the_company_mark(boot: types.ModuleType) -> None:
	sys.modules["frappe"].workspaces.add("Tasman Ridge")
	bootinfo = _bootinfo()
	boot.extend_bootinfo(bootinfo)
	erpnext, dockethand = bootinfo["app_data"]
	assert dockethand["app_logo_url"] == "/assets/dockethand/images/tasman-ridge-mark.svg"
	assert dockethand["app_title"] == "Home"
	assert erpnext == _bootinfo()["app_data"][0]
	# The assistant's own boot data is still only for users who may use it.
	assert "dockethand" not in bootinfo


def test_a_site_without_the_demo_keeps_dockethands_name_and_mark(boot: types.ModuleType) -> None:
	bootinfo = _bootinfo()
	boot.extend_bootinfo(bootinfo)
	assert bootinfo == _bootinfo()
	assert bootinfo["app_data"][1]["app_logo_url"] == "/assets/dockethand/images/dockethand-mark.svg"


def test_the_company_mark_ships_with_the_app(boot: types.ModuleType) -> None:
	site = importlib.import_module("dockethand.demo.steps.site")
	asset = site.MARK.removeprefix("/assets/dockethand/")
	assert asset == "images/tasman-ridge-mark.svg"
	assert (Path(hooks.__file__).parent / "public" / asset).is_file()
	assert boot.APP == hooks.add_to_apps_screen[0]["name"]
