"""Facts about a site that the Site checks workflow asserts, read inside the backend container.

    docker compose -f docker/compose.yaml exec -T backend env/bin/python - usage dockethand.localhost \
        < .github/scripts/site_facts.py

`usage SITE` fails unless the site's turns include replayed ones and none answered by a model: the job
has no model keys, so a model turn would mean replay was not used. `plain SITE` fails unless the app
is installed, the usage workspace exists and the Settings form's list of missing pieces can be read.
`installed SITE` fails unless the Dockethand User role exists, Dockethand Settings has its defaults (a
provider and at least one record type to read) and Frappe's own MCP server is off. Prints what it
found and exits 1 on any failure. Changes nothing.
"""

import sys

import frappe


def usage() -> list[str]:
	rows = frappe.get_all(
		"Dockethand Chat Turn", fields=["answered_by", {"COUNT": "*", "as": "n"}], group_by="answered_by"
	)
	counts = {row.answered_by or "not set": row.n for row in rows}
	print(f"Turns by who answered them: {counts or 'none'}")
	problems = []
	if counts.get("Model"):
		problems.append(f"{counts['Model']} turns were answered by a model")
	if not counts.get("Replay"):
		problems.append("no replayed turns: the rehearsal or the smoke test did not run in replay mode")
	return problems


def plain() -> list[str]:
	from dockethand.readiness import missing_pieces
	from dockethand.usage_workspace import WORKSPACE

	problems = []
	apps = frappe.get_installed_apps()
	print(f"Installed apps: {', '.join(apps)}")
	if "dockethand" not in apps:
		problems.append("dockethand is not installed")
	if frappe.db.exists("Workspace", WORKSPACE):
		print(f"Workspace {WORKSPACE!r} exists")
	else:
		problems.append(f"no workspace {WORKSPACE!r}")
	pieces = missing_pieces()
	print(f"Missing pieces: {[piece['code'] for piece in pieces] or 'none'}")
	return problems


def installed() -> list[str]:
	from dockethand.access import DOCKETHAND_USER_ROLE
	from dockethand.install import FRAPPE_MCP_FIELD

	problems = []
	if frappe.db.exists("Role", DOCKETHAND_USER_ROLE):
		print(f"Role {DOCKETHAND_USER_ROLE!r} exists")
	else:
		problems.append(f"no role {DOCKETHAND_USER_ROLE!r}")
	settings = frappe.get_single("Dockethand Settings")
	print(
		f"Dockethand Settings: provider {settings.provider!r}, {len(settings.allowed_doctypes)} record types, "
		f"{len(settings.allowed_reports)} reports"
	)
	if not settings.provider:
		problems.append("Dockethand Settings names no provider")
	if not settings.allowed_doctypes:
		problems.append("Dockethand Settings allows no record types")
	mcp = frappe.db.get_single_value("System Settings", FRAPPE_MCP_FIELD)
	print(f"System Settings {FRAPPE_MCP_FIELD}: {mcp}")
	if mcp:
		problems.append("Frappe's own MCP server is on")
	return problems


def main() -> int:
	command, site = sys.argv[1], sys.argv[2]
	frappe.init(site=site, sites_path="sites")
	frappe.connect()
	frappe.set_user("Administrator")
	try:
		problems = {"usage": usage, "plain": plain, "installed": installed}[command]()
	finally:
		frappe.db.rollback()
		frappe.destroy()
	for problem in problems:
		print(f"FAIL  {problem}")
	return 1 if problems else 0


if __name__ == "__main__":
	sys.exit(main())
