"""`dockethand.access` against a stand-in for the two frappe names it uses."""

import importlib
import sys
import types
from collections.abc import Iterator

import pytest

ROLES = {
	"Administrator": ["Administrator", "System Manager", "Dockethand User", "All"],
	"site.manager@example.com": ["System Manager", "All"],
	"dockethand.user@example.com": ["Dockethand User", "Stock User", "All"],
	"accounts@example.com": ["Accounts User", "All"],
	"Guest": ["Guest"],
}


@pytest.fixture
def access(monkeypatch: pytest.MonkeyPatch) -> Iterator[types.ModuleType]:
	fake = types.ModuleType("frappe")
	fake.session = types.SimpleNamespace(user="Guest")
	fake.get_roles = lambda user: ROLES[user]
	monkeypatch.setitem(sys.modules, "frappe", fake)
	monkeypatch.delitem(sys.modules, "dockethand.access", raising=False)
	module = importlib.import_module("dockethand.access")
	yield module
	sys.modules.pop("dockethand.access", None)


@pytest.mark.parametrize(
	("user", "allowed"),
	[
		("Administrator", True),
		("dockethand.user@example.com", True),
		("site.manager@example.com", False),
		("accounts@example.com", False),
		("Guest", False),
	],
)
def test_only_the_dockethand_user_role_grants_use(access: types.ModuleType, user: str, allowed: bool) -> None:
	assert access.can_use_dockethand(user) is allowed


def test_defaults_to_the_session_user(access: types.ModuleType) -> None:
	sys.modules["frappe"].session.user = "dockethand.user@example.com"
	assert access.can_use_dockethand() is True
