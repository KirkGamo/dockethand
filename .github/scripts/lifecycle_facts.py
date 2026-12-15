"""What the upgrade and uninstall checks set up and assert on a site, run from the bench directory.

    env/bin/python /tmp/dockethand/.github/scripts/lifecycle_facts.py COMMAND SITE

`customise SITE` makes the changes an administrator would (provider, one allowlist row removed, a
user given the Dockethand User role), commits them and writes what it did to /tmp/customised.json.
`customised SITE` fails unless those changes are still there. `fingerprint SITE` prints, as sorted
JSON, everything of Dockethand's that a migrate could change, so two runs can be compared.
`remove-row SITE DOCTYPE` takes a record type off the allowlist and commits; `row-gone SITE DOCTYPE`
fails if it is back. `present SITE` prints the `leftovers` list while the app is installed.
`prepare-uninstall SITE` stores a test API key and gives a user the role, so the uninstall has a
stored password and a role holder to deal with. `leftovers SITE` prints what is left of Dockethand
on the site and fails if any of it should have gone. `fresh SITE` fails unless the settings look like
a first install's: the default provider, a non-empty allowlist and nothing the checklist calls
unreadable. Only `customise`, `remove-row` and `prepare-uninstall` change anything; the others roll back.

It imports nothing from Dockethand except in `fresh`, so `leftovers` also runs once the app is gone.
"""

import json
import sys
from pathlib import Path

import frappe

SETTINGS = "Dockethand Settings"
ROLE = "Dockethand User"
MODULE = "Dockethand"
WORKSPACE = "Dockethand usage"
CUSTOM_FIELDS = ("Customer-d365_customer_account", "Supplier-d365_vendor_account", "Item-d365_item_number")
MARKER = "dockethand_allowlists_seeded"
REPLAY_KEY = "dockethand_replay"
RECORD = Path("/tmp/customised.json")
UPGRADE_USER = "upgrade.check@example.com"
# One the security check does not need, so the upgraded site runs as many checks as a new one.
REMOVED_ROW = "Supplier Quotation"
UNINSTALL_USER = "uninstall.check@example.com"


def _give_role(email: str) -> None:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Lifecycle check", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.add_roles(ROLE)


def _holders() -> list[str]:
	return sorted(frappe.get_all("Has Role", filters={"role": ROLE, "parenttype": "User"}, pluck="parent"))


def customise() -> list[str]:
	settings = frappe.get_single(SETTINGS)
	removed = REMOVED_ROW
	if removed not in [row.document_type for row in settings.allowed_doctypes]:
		return [f"{removed} is not on the allowlist to remove"]
	settings.provider = "anthropic"
	settings.allowed_doctypes = [row for row in settings.allowed_doctypes if row.document_type != removed]
	settings.save(ignore_permissions=True)
	_give_role(UPGRADE_USER)
	frappe.db.commit()
	record = {"provider": "anthropic", "removed": removed, "user": UPGRADE_USER}
	RECORD.write_text(json.dumps(record))
	print(f"Customised: {record}")
	return []


def customised() -> list[str]:
	record = json.loads(RECORD.read_text())
	settings = frappe.get_single(SETTINGS)
	rows = [row.document_type for row in settings.allowed_doctypes]
	print(f"Provider {settings.provider!r}; record types {rows}; role holders {_holders()}")
	problems = []
	if settings.provider != record["provider"]:
		problems.append(f"the provider went from {record['provider']!r} to {settings.provider!r}")
	if record["removed"] in rows:
		problems.append(f"the removed allowlist row {record['removed']!r} came back")
	if not rows:
		problems.append("the allowlist is empty")
	if record["user"] not in _holders():
		problems.append(f"{record['user']} no longer holds {ROLE}")
	for name in CUSTOM_FIELDS:
		if not frappe.db.exists("Custom Field", name):
			problems.append(f"no custom field {name}")
	return problems


def _rows(doctype: str, filters: dict, fields: list[str]) -> list[dict]:
	return [dict(row) for row in frappe.get_all(doctype, filters=filters, fields=fields, order_by="name")]


TIMESTAMPS = ("creation", "modified", "modified_by", "owner")


def _all_but_modified(doctype: str, filters: dict) -> list[dict]:
	rows = frappe.get_all(doctype, filters=filters, fields=["*"], order_by="name")
	return [{k: v for k, v in row.items() if k not in TIMESTAMPS} for row in rows]


def fingerprint() -> list[str]:
	settings = frappe.get_single(SETTINGS)
	facts = {
		"settings": frappe.db.get_singles_dict(SETTINGS),
		"allowed_doctypes": [row.as_dict(no_default_fields=True) for row in settings.allowed_doctypes],
		"allowed_reports": [row.as_dict(no_default_fields=True) for row in settings.allowed_reports],
		"workspace": _rows("Workspace", {"name": WORKSPACE}, ["name", "modified", "content"]),
		"number_cards": _rows("Number Card", {"module": MODULE}, ["name", "modified"]),
		"charts": _rows("Dashboard Chart", {"module": MODULE}, ["name", "modified"]),
		# Frappe imports every fixture file again on each migrate, which writes the records afresh
		# whatever they hold, so the fixtures are compared on every column but their timestamps.
		"custom_fields": _all_but_modified("Custom Field", {"name": ["in", CUSTOM_FIELDS]}),
		"role": _all_but_modified("Role", {"name": ROLE}),
		"role_holders": _holders(),
		"enable_mcp": frappe.db.get_single_value("System Settings", "enable_mcp"),
		"marker": frappe.db.get_default(MARKER),
	}
	print(json.dumps(facts, sort_keys=True, indent=1, default=str))
	return []


def prepare_uninstall() -> list[str]:
	settings = frappe.get_single(SETTINGS)
	# A stand-in, not a key: it only has to leave a row in the password table.
	settings.api_key = "uninstall-check-not-a-key"
	settings.save(ignore_permissions=True)
	_give_role(UNINSTALL_USER)
	frappe.db.commit()
	print(f"Stored a stand-in API key and gave {UNINSTALL_USER} the {ROLE} role")
	return []


def _by_module(doctype: str) -> list[str]:
	if not frappe.get_meta(doctype).has_field("module"):
		return []
	return frappe.get_all(doctype, filters={"module": MODULE}, pluck="name")


def _matching(doctype: str, conditions: dict[str, object], fields: list[str] | None = None) -> list:
	"""Rows of `doctype` meeting any of `conditions`, skipping fields this Frappe does not have."""
	if not frappe.db.exists("DocType", doctype):
		return []
	meta = frappe.get_meta(doctype)
	or_filters = {field: value for field, value in conditions.items() if meta.has_field(field)}
	if not or_filters:
		return []
	return frappe.get_all(
		doctype, or_filters=or_filters, fields=fields or ["name"], pluck=None if fields else "name"
	)


def _count(sql: str, *values: object) -> int:
	# Read-only: tables that no doctype describes once the app is gone.
	return int(frappe.db.sql(sql, values)[0][0])


def leftovers() -> list[str]:
	must_go: dict[str, object] = {
		"doctypes in the module": frappe.get_all("DocType", filters={"module": MODULE}, pluck="name"),
		"doctypes named Dockethand": frappe.get_all(
			"DocType", filters={"name": ["like", "Dockethand %"]}, pluck="name"
		),
		"tables": sorted(t for t in frappe.db.get_tables(cached=False) if t.startswith("tabDockethand")),
		"module def": frappe.get_all("Module Def", filters={"name": MODULE}, pluck="name"),
		"installed application row": frappe.get_all(
			"Installed Application", filters={"app_name": "dockethand"}, pluck="name"
		),
		"workspaces": frappe.get_all(
			"Workspace", or_filters={"name": WORKSPACE, "module": MODULE}, pluck="name"
		),
		"number cards": _by_module("Number Card"),
		"dashboard charts": _by_module("Dashboard Chart"),
		"dashboard chart sources": _by_module("Dashboard Chart Source"),
		"reports": _by_module("Report"),
		"pages": _by_module("Page"),
		"custom fields": frappe.get_all(
			"Custom Field", or_filters={"name": ["in", CUSTOM_FIELDS], "module": MODULE}, pluck="name"
		),
		"property setters": _by_module("Property Setter"),
		"settings values (Singles rows)": _count(
			"select count(*) from `tabSingles` where doctype like 'Dockethand%%'"
		),
		"stored passwords (__Auth rows)": _count(
			"select count(*) from `__Auth` where doctype like 'Dockethand%%'"
		),
		"site defaults": frappe.get_all(
			"DefaultValue", filters={"defkey": ["like", "dockethand%"]}, fields=["parent", "defkey"]
		),
		"replay switch in site config": frappe.conf.get(REPLAY_KEY),
	}
	named = ["like", "Dockethand%"]
	must_go.update(
		{
			# Site config keys only an operator writes are kept by design; CI sets none, so any
			# found here the app wrote itself.
			"other site config keys": sorted(
				key for key in frappe.conf if key.startswith("dockethand") and key != REPLAY_KEY
			),
			"scheduled job types": frappe.get_all(
				"Scheduled Job Type", filters={"method": ["like", "dockethand.%"]}, pluck="name"
			),
			"files attached to Dockethand records": frappe.db.count("File", {"attached_to_doctype": named}),
			"custom permissions": frappe.db.count("Custom DocPerm", {"parent": named}),
			"comments": frappe.db.count("Comment", {"reference_doctype": named}),
			# The apps screen tile (`add_to_apps_screen`) and anything in Desk's sidebars.
			"desktop icons": _matching(
				"Desktop Icon", {"app": "dockethand", "label": "Dockethand", "link_to": WORKSPACE}
			),
			"workspace sidebars": _matching(
				"Workspace Sidebar", {"app": "dockethand", "module": MODULE, "title": named}
			),
			"workspace sidebar items": _matching(
				"Workspace Sidebar Item", {"link_to": named}, ["parent", "link_to"]
			),
			"sidebars": _matching("Sidebar", {"app": "dockethand", "module": MODULE, "title": named}),
			"sidebar items": _matching("Sidebar Item", {"link_to": named}, ["parent", "link_to"]),
			"custom sidebars": _matching("Custom Sidebar", {"module": MODULE, "sidebar": named}),
		}
	)
	kept = {
		"role": frappe.get_all("Role", filters={"name": ROLE}, pluck="name"),
		"role holders": _holders(),
		"System Settings enable_mcp": frappe.db.get_single_value("System Settings", "enable_mcp"),
		"versions": frappe.db.count("Version", {"ref_doctype": named}),
		"deleted documents": frappe.db.count("Deleted Document", {"deleted_doctype": named}),
	}
	print("Left after uninstall that must be gone:")
	for name, value in must_go.items():
		print(f"  {name}: {value or 'none'}")
	print("Left after uninstall on purpose, or Frappe's own records:")
	for name, value in kept.items():
		print(f"  {name}: {'none' if value in (None, []) else value}")
	return [f"still there after uninstall: {name} ({value})" for name, value in must_go.items() if value]


def present() -> list[str]:
	"""The same list as `leftovers`, taken while the app is installed, so the log shows what the
	uninstall had to remove. Never fails."""
	leftovers()
	return []


def remove_row(doctype: str) -> list[str]:
	settings = frappe.get_single(SETTINGS)
	if doctype not in [row.document_type for row in settings.allowed_doctypes]:
		return [f"{doctype} is not on the allowlist to remove"]
	settings.allowed_doctypes = [row for row in settings.allowed_doctypes if row.document_type != doctype]
	settings.save(ignore_permissions=True)
	frappe.db.commit()
	print(f"Removed {doctype} from the allowlist")
	return []


def row_gone(doctype: str) -> list[str]:
	rows = [row.document_type for row in frappe.get_single(SETTINGS).allowed_doctypes]
	print(f"Record types on the allowlist: {rows}")
	return [f"{doctype} is back on the allowlist"] if doctype in rows else []


def fresh() -> list[str]:
	from dockethand.defaults import DEFAULT_PROVIDER
	from dockethand.readiness import missing_pieces

	settings = frappe.get_single(SETTINGS)
	codes = [piece["code"] for piece in missing_pieces()]
	print(
		f"After reinstalling: provider {settings.provider!r}, {len(settings.allowed_doctypes)} record "
		f"types, {len(settings.allowed_reports)} reports, marker {frappe.db.get_default(MARKER)!r}, "
		f"replay {frappe.conf.get(REPLAY_KEY)!r}, missing pieces {codes}"
	)
	problems = []
	if settings.provider != DEFAULT_PROVIDER:
		problems.append(f"the provider is {settings.provider!r}, not the default {DEFAULT_PROVIDER!r}")
	if not settings.allowed_doctypes or not settings.allowed_reports:
		problems.append("the default allowlists were not added again")
	if "nothing_readable" in codes:
		problems.append("the checklist says Dockethand may not read anything")
	if settings.get_password("api_key", raise_exception=False):
		problems.append("the API key from before the uninstall is back")
	if frappe.conf.get(REPLAY_KEY):
		problems.append("replay is still switched on")
	return problems


COMMANDS = {
	"customise": customise,
	"customised": customised,
	"fingerprint": fingerprint,
	"prepare-uninstall": prepare_uninstall,
	"leftovers": leftovers,
	"present": present,
	"remove-row": remove_row,
	"row-gone": row_gone,
	"fresh": fresh,
}


def main() -> int:
	command, site, args = sys.argv[1], sys.argv[2], sys.argv[3:]
	frappe.init(site=site, sites_path="sites")
	frappe.connect()
	frappe.set_user("Administrator")
	try:
		problems = COMMANDS[command](*args)
	finally:
		frappe.db.rollback()
		frappe.destroy()
	for problem in problems:
		print(f"FAIL  {problem}")
	return 1 if problems else 0


if __name__ == "__main__":
	sys.exit(main())
