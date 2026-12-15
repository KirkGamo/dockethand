"""`dockethand.uninstall` against a stand-in for the frappe names it uses."""

import importlib
import sys
import types
from collections.abc import Iterator

import pytest

from dockethand import hooks
from dockethand.defaults import REPLAY_KEY


class FakeSite:
	def __init__(self) -> None:
		self.installed_apps = ["frappe", "erpnext"]
		self.calls: list[str] = []


@pytest.fixture
def uninstall(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[types.ModuleType, FakeSite]]:
	site = FakeSite()
	fake = types.ModuleType("frappe")
	fake.get_installed_apps = lambda: list(site.installed_apps)
	fake.db = types.SimpleNamespace(commit=lambda: site.calls.append("commit"))
	installer = types.ModuleType("frappe.installer")
	installer.update_site_config = lambda key, value: site.calls.append(f"site config {key}={value}")
	install = types.ModuleType("dockethand.install")
	install.clear_allowlists_marker = lambda: site.calls.append("clear marker")
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.setitem(sys.modules, "frappe.installer", installer)
	monkeypatch.setitem(sys.modules, "dockethand.install", install)
	monkeypatch.delitem(sys.modules, "dockethand.uninstall", raising=False)
	module = importlib.import_module("dockethand.uninstall")
	yield module, site
	sys.modules.pop("dockethand.uninstall", None)


def test_an_uninstall_clears_the_marker_commits_it_and_drops_the_replay_switch(
	uninstall: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = uninstall
	module.after_uninstall()
	assert site.calls == ["clear marker", "commit", f"site config {REPLAY_KEY}=None"]
	assert "allowlists marker" in capsys.readouterr().out


def test_a_dry_run_leaves_everything_because_the_app_is_still_installed(
	uninstall: tuple[types.ModuleType, FakeSite], capsys: pytest.CaptureFixture[str]
) -> None:
	module, site = uninstall
	site.installed_apps.append("dockethand")
	module.after_uninstall()
	assert site.calls == []
	assert capsys.readouterr().out == ""


def test_the_hook_is_registered_for_uninstall_only() -> None:
	assert hooks.after_uninstall == ["dockethand.uninstall.after_uninstall"]
	assert not getattr(hooks, "before_uninstall", None)
	for name in ("after_install", "after_migrate"):
		assert "dockethand.uninstall.after_uninstall" not in getattr(hooks, name)
