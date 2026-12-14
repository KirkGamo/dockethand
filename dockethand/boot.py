"""Boot data for Desk, so the panel needs no request before it is opened (docs/contracts.md 5.1)."""

import frappe

from dockethand.access import can_use_dockethand
from dockethand.settings import load_config

# The app's name in `add_to_apps_screen`, which is how Desk's `app_data` names it.
APP = "dockethand"
# What the app is called on a seeded demo site: the apps-screen tile and the app switcher.
HOME_TITLE = "Home"


def extend_bootinfo(bootinfo: dict) -> None:
	"""Add `dockethand` for users who may use it. Its absence tells the browser to show nothing."""
	show_demo_home_as_the_company(bootinfo)
	if not can_use_dockethand():
		return
	config = load_config()
	bootinfo["dockethand"] = {
		"enabled": config.enabled,
		"configured": config.configured,
		"user_name": frappe.utils.get_fullname(frappe.session.user),
	}


def show_demo_home_as_the_company(bootinfo: dict) -> None:
	"""On a site the demo seed has set up, present Dockethand's Desk app as the company's home.

	The app's sidebar is the company's ("Tasman Ridge", a label the seed sets), and its apps-screen
	tile opens the company's workspace, whose first sidebar row is "Home". Desk draws a dock-less
	app's logo beside that sidebar title (`SidebarHeader.get_header_logo`) and puts the app's logo
	and title on the tile and in the header's app switcher, all from `app_data`. Left alone they
	would show Dockethand's mark beside the company's name, directly above the assistant's own row with
	the same mark. So the app takes the company's mark and the title "Home": the tile is too narrow
	for "Tasman Ridge", and the sidebar header keeps the company's name from the sidebar's label.
	The hook keeps Dockethand's name and mark, so a site without the demo data is unchanged.

	The override is lost after a Workspace Manager saves a workspace, until the next reload: Desk
	then replaces `frappe.boot.app_data` with Frappe's `workspace_payload`, which does not run
	`extend_bootinfo`.
	"""
	if not is_demo_site():
		return
	from dockethand.demo.steps.site import MARK

	for app in bootinfo.get("app_data") or []:
		if app.get("app_name") == APP:
			app["app_logo_url"] = MARK
			app["app_title"] = HOME_TITLE


def is_demo_site() -> bool:
	"""Whether the demo seed has set this site up, judged by its home workspace. Everything that
	differs on the demo site (the home tile, the starter prompts) asks this, so the two cannot
	disagree. The site config key `dockethand_demo_site` is not used: it marks the site the demo stack
	created, which only has the demo data once the seed has run, and it guards the reset."""
	from dockethand.demo.steps.site import WORKSPACE

	return bool(frappe.db.exists("Workspace", WORKSPACE))
