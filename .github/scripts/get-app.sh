#!/usr/bin/env bash
# Installs Dockethand on a standard bench the way the install guide does: `bench get-app`, then
# `install-app` on a new site. Runs inside the frappe/erpnext image (bench-common.sh). The app comes
# from the checkout mounted at /tmp/dockethand rather than from GitHub, so the commit under test is
# the one installed.
#   .github/scripts/get-app.sh SITE
set -euo pipefail
source /tmp/dockethand/.github/scripts/bench-common.sh

site=$1

configure_bench
bench get-app "$checkout"
test -d apps/dockethand/.git
grep -qx dockethand sites/apps.txt

new_erpnext_site "$site"
bench --site "$site" install-app dockethand

apps=$(bench --site "$site" list-apps)
echo "$apps"
grep -q '^dockethand[[:space:]]' <<<"$apps"
jq -e 'keys | any(startswith("dockethand"))' sites/assets/assets.json >/dev/null \
	|| { echo "bench get-app built no Dockethand assets" >&2; exit 1; }
workspace=$(bench --site "$site" execute frappe.db.exists --args '["Workspace", "Dockethand usage"]')
# bench execute prints the name it found, or nothing when there is none.
grep -qx 'Dockethand usage' <<<"$workspace" || { echo "No Dockethand usage workspace: $workspace" >&2; exit 1; }
facts site_facts.py installed "$site"
echo "Dockethand is installed on $site with bench get-app"
