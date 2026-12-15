#!/usr/bin/env bash
# Uninstalls Dockethand from a site that get-app.sh installed it on, checks what is left, installs it
# again and checks the site starts as a first install does; then uninstalls it, removes it from the
# bench, gets it again from the checkout and installs it once more. Runs inside the frappe/erpnext
# image (bench-common.sh).
#   .github/scripts/uninstall.sh SITE
set -euo pipefail
source /tmp/dockethand/.github/scripts/bench-common.sh

site=$1
# Captured first: grep -q stops reading early, which fails the pipeline under pipefail.
installed() {
	local apps
	apps=$(bench --site "$site" list-apps)
	grep -q '^dockethand[[:space:]]' <<<"$apps"
}

echo "::group::Give the site a stored API key, a role holder and the replay switch"
facts lifecycle_facts.py prepare-uninstall "$site"
bench --site "$site" set-config -p dockethand_replay 1

# Frappe stores Desktop Icon rows, among them the apps screen tile `add_to_apps_screen` asks for,
# only on a site whose desktop page is the icon grid; switch to it so the uninstall has icons to
# remove.
stage "Give the site the Desktop Icons page and Dockethand's icons"
bench --site "$site" execute frappe.db.set_single_value --args '["Desktop Settings", "desktop_page", "Desktop Icons"]'
bench --site "$site" execute frappe.utils.install.create_desktop_icons_for_app --args '["dockethand"]'
icon=$(bench --site "$site" execute frappe.db.exists --args '["Desktop Icon", "Dockethand"]')
grep -qx Dockethand <<<"$icon" || { echo "::error::No Dockethand desktop icon to uninstall: $icon"; exit 1; }
echo "Before the uninstall:"
facts lifecycle_facts.py present "$site"

# Frappe runs the uninstall hooks on a dry run too; it must change nothing.
stage "uninstall-app --dry-run changes nothing"
bench --site "$site" uninstall-app dockethand --dry-run
installed || { echo "::error::A dry run uninstalled Dockethand"; exit 1; }
jq -e '.dockethand_replay == 1' "sites/$site/site_config.json" >/dev/null \
	|| { echo "::error::A dry run cleared the replay switch"; exit 1; }
marker=$(bench --site "$site" execute frappe.db.get_default --args '["dockethand_allowlists_seeded"]')
[ "$marker" = 1 ] || { echo "::error::A dry run cleared the allowlists marker (got '$marker')"; exit 1; }

stage "Uninstall Dockethand"
bench --site "$site" uninstall-app dockethand --yes --no-backup
if installed; then
	echo "::error::Dockethand is still installed on $site"
	exit 1
fi

stage "What the uninstall left"
facts lifecycle_facts.py leftovers "$site" || { echo "::error::The uninstall left things it should have removed"; exit 1; }

# Releases up to 0.4.0 left the allowlists marker behind; installing this one must still add the
# default allowlists.
stage "Leave a marker as releases up to 0.4.0 did"
bench --site "$site" execute frappe.db.set_default --args '["dockethand_allowlists_seeded", "1"]'
marker=$(bench --site "$site" execute frappe.db.get_default --args '["dockethand_allowlists_seeded"]')
[ "$marker" = 1 ] || { echo "::error::Could not leave a marker (got '$marker')"; exit 1; }

stage "Install it again: the site starts as a first install does"
bench --site "$site" install-app dockethand
facts site_facts.py installed "$site"
facts site_facts.py plain "$site"
facts lifecycle_facts.py fresh "$site" || { echo "::error::A reinstall did not start like a first install"; exit 1; }

stage "Uninstall it again and remove it from the bench"
bench --site "$site" uninstall-app dockethand --yes --no-backup
bench remove-app dockethand --no-backup
if [ -e apps/dockethand ] || grep -qx dockethand sites/apps.txt; then
	echo "::error::bench remove-app left the app in the bench"
	exit 1
fi
if env/bin/python -c "import dockethand" 2>/dev/null; then
	echo "::error::bench remove-app left the dockethand package importable"
	exit 1
fi

stage "Get it again and install it"
bench get-app "$checkout"
bench --site "$site" install-app dockethand
facts site_facts.py installed "$site"
facts lifecycle_facts.py fresh "$site"
echo "::endgroup::"
echo "Dockethand uninstalled, reinstalled, removed from the bench and installed again on $site"
