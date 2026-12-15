"""What Dockethand does once, when it is installed on a site."""

import frappe
from frappe.core.doctype.system_settings.system_settings import clear_system_settings_cache
from frappe.defaults import clear_default

from dockethand.settings import ALLOWLISTS_SEEDED, ensure_defaults

MODULE = "Dockethand"
SYSTEM_SETTINGS = "System Settings"
FRAPPE_MCP_FIELD = "enable_mcp"
FRAPPE_MCP_OFF_MESSAGE = (
	"Dockethand switched off Frappe's own MCP server (System Settings, Enable MCP); "
	"docs/mcp.md in the Dockethand repository explains why and what turning it back on exposes."
)


def clear_allowlists_marker() -> None:
	"""Forget that the default allowlists were added, so they are added again."""
	clear_default(key=ALLOWLISTS_SEEDED, parent="__default")


def allowlists_marker_is_stale() -> bool:
	"""Whether the allowlists marker was left by an earlier install of the app on this site.

	Frappe creates the Dockethand Module Def when the app is installed, keeps it through
	`install-app --force`, and deletes it on uninstall. A marker older than the Module Def was
	therefore set before the app's last uninstall; one set after it belongs to this install. Whether
	Dockethand Settings is stored cannot tell the two apart: Frappe saves every single doctype that
	has no stored values (`installer.init_singles`) before it runs `after_install`.
	"""
	marker = frappe.db.get_value(
		"DefaultValue", {"parent": "__default", "defkey": ALLOWLISTS_SEEDED}, "creation"
	)
	if not marker:
		return False
	installed = frappe.db.get_value("Module Def", MODULE, "creation")
	return bool(installed) and marker < installed


def fill_in_settings() -> None:
	"""Fill in Dockethand Settings and add the default allowlists, at install.

	An install after an uninstall starts from new settings: uninstalling deletes Dockethand Settings
	with the rest of the module. Releases up to 0.4.0 left the allowlists marker behind, which would
	keep the new allowlists empty, so a stale marker is cleared first. On `install-app --force` over
	a site that has the app the marker is current and stays, so allowlist rows an administrator
	removed are not added back.
	"""
	if allowlists_marker_is_stale():
		clear_allowlists_marker()
	ensure_defaults()


def switch_off_frappe_mcp() -> None:
	"""Switch off Frappe's generic MCP server (`/api/v2/mcp`), once, at install.

	It offers every system user create, update, delete and call-method tools outside Dockethand's
	allowlists, sign-off and log (docs/adr/0011-read-tools-as-an-mcp-server.md). This runs only on
	install, never on migrate: an administrator who turns it back on has chosen to.

	The value is written directly rather than by saving System Settings, because on a new site the
	setup wizard has not yet filled the fields that saving the doc insists on. Only a stored 0 counts
	as off: with no stored row, a later save of the settings can write the field's default, which is on.
	"""
	if not frappe.get_meta(SYSTEM_SETTINGS).has_field(FRAPPE_MCP_FIELD):
		return
	stored = frappe.db.get_singles_dict(SYSTEM_SETTINGS).get(FRAPPE_MCP_FIELD)
	if stored is not None and str(stored) == "0":
		return
	frappe.db.set_single_value(SYSTEM_SETTINGS, FRAPPE_MCP_FIELD, 0)
	clear_system_settings_cache()
	print(FRAPPE_MCP_OFF_MESSAGE)
