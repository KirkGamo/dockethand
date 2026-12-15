"""What Dockethand clears when it is uninstalled from a site, beyond what Frappe removes itself.

Frappe's `uninstall-app` deletes everything in the Dockethand module: the doctypes and their data,
Dockethand Settings and its stored API key, the usage workspace with its cards and charts, and the
custom fields. Two things the app wrote sit outside the module and would outlive it:

- the marker that the default allowlists were added (a site default), which would leave a reinstall
  with empty allowlists;
- the replay switch in site config, which `bench dockethand-replay on` writes, and which would have
  a reinstalled site answer from the replay script instead of its model.

Kept on purpose: the Dockethand User role and who holds it (a reinstall gives the same people access
again; deleting a role means editing every user who holds it), Frappe's own MCP server, still off
(switching on generic write tools is the administrator's decision, not a side effect of removing an
app), and site config keys only an operator writes by hand.
"""

import frappe
from frappe.installer import update_site_config

from dockethand.defaults import REPLAY_KEY
from dockethand.install import clear_allowlists_marker

APP = "dockethand"


def after_uninstall() -> None:
	"""Clear what the app left outside its module, once Frappe has removed the app from the site.

	Frappe runs this hook for `uninstall-app --dry-run` too, so it acts only when the app is really
	gone from the site's installed apps. `--dry-run --force` on a site without the app does clear
	them: the marker is stale there and the replay switch does nothing without the app. Frappe
	commits its own deletions before this runs and does not commit after it, so the marker's removal
	is committed here.
	"""
	if APP in frappe.get_installed_apps():
		return
	clear_allowlists_marker()
	frappe.db.commit()
	try:
		update_site_config(REPLAY_KEY, "None")
	except OSError as error:
		# The uninstall itself is done; Frappe's own after-uninstall steps must still run.
		print(
			f"Dockethand could not remove {REPLAY_KEY} from site config ({error}). Remove it with: "
			f"bench --site {frappe.local.site} set-config {REPLAY_KEY} None"
		)
		return
	print("Dockethand cleared its allowlists marker and the replay switch from this site.")
