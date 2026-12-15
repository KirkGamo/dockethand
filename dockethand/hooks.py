app_name = "dockethand"
app_title = "Dockethand"
app_publisher = "Kirk Gamo"
app_description = (
	"An assistant built into ERPNext Desk that answers questions and drafts documents "
	"from plain-language requests."
)
app_email = "kirkgamo@gmail.com"
app_license = "gpl-3.0"

required_apps = ["erpnext"]

# Desk: a small launcher on every page; the panel itself is loaded on first open.
app_include_js = "dockethand.bundle.js"
app_include_css = "dockethand.bundle.css"

extend_bootinfo = "dockethand.boot.extend_bootinfo"

# The browser tab's icon on Desk and on the sign-in page, which both take it from the website
# context: the last installed app's hook wins over ERPNext's, and Website Settings' own favicon, when
# set, wins over both (the demo seed sets the Tasman Ridge mark). /favicon.ico redirects to whichever
# icon that is (dockethand/favicon.py).
website_context = {"favicon": "/assets/dockethand/images/dockethand-mark.svg"}
page_renderer = ["dockethand.favicon.FaviconRedirect"]

# Frappe 16 opens /desk on the apps screen and has no setting to skip it, so the demo's home
# workspace gets a tile there. It shows only on a site the demo seed has set up. The hook's title is
# also the app's name everywhere in Desk (the sidebar header shows it even where the tile is hidden),
# so it stays "Dockethand". On a site the seed has set up, `extend_bootinfo` gives the app the
# company's mark and the title "Home" instead (`dockethand.boot`).
add_to_apps_screen = [
	{
		"name": "dockethand",
		"logo": "/assets/dockethand/images/dockethand-mark.svg",
		"title": "Dockethand",
		"route": "/desk/tasman-ridge",
		"has_permission": "dockethand.demo.steps.site.has_home_workspace",
	}
]

# Synced on install and on every migrate. The custom fields hold the D365 keys the import command
# matches on (dockethand/demo/d365); the filter keeps export-fixtures from picking up anyone else's.
fixtures = [
	{"dt": "Role", "filters": [["name", "=", "Dockethand User"]]},
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Customer-d365_customer_account",
					"Supplier-d365_vendor_account",
					"Item-d365_item_number",
				],
			]
		],
	},
]

# Settings defaults and the default allowlists, without overwriting an administrator's edits; an
# install adds the default allowlists even if an earlier install's marker was left behind.
# Frappe's own MCP server is switched off once, at install only: turning it back on afterwards is
# the administrator's choice, so nothing switches it off again on migrate. The usage workspace for
# System Managers is created at install, and again by a migrate that finds it deleted; it comes after
# the settings, whose price currency names the cost card. A failure there fails an install but only
# logs an error on migrate.
after_install = [
	"dockethand.install.fill_in_settings",
	"dockethand.install.switch_off_frappe_mcp",
	"dockethand.usage_workspace.ensure_usage_workspace",
]
after_migrate = [
	"dockethand.install.clear_allowlists_marker",
	"dockethand.settings.ensure_defaults",
	"dockethand.usage_workspace.ensure_usage_workspace_on_migrate",
]
# Frappe deletes the Dockethand module on uninstall; this clears the two things the app wrote outside
# it, so a reinstall starts as a first install does (dockethand/uninstall.py says what stays, and why).
after_uninstall = ["dockethand.uninstall.after_uninstall"]

# A Dockethand User reads only their own sessions, turns, actions and tool log entries
# (docs/contracts.md section 7).
has_permission = {
	"Dockethand Chat Session": "dockethand.access.has_permission",
	"Dockethand Chat Turn": "dockethand.access.has_permission",
	"Dockethand Action": "dockethand.access.has_permission",
	"Dockethand Tool Log": "dockethand.access.has_permission",
}
permission_query_conditions = {
	"Dockethand Chat Session": "dockethand.access.permission_query_conditions",
	"Dockethand Chat Turn": "dockethand.access.permission_query_conditions",
	"Dockethand Action": "dockethand.access.permission_query_conditions",
	"Dockethand Tool Log": "dockethand.access.permission_query_conditions",
}
