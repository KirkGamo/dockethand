#!/usr/bin/env bash
# Installs Dockethand on a standard bench the way the install guide does: `bench get-app`, then
# `install-app` on a new site. Runs inside the frappe/erpnext image, whose bench has Frappe and
# ERPNext, with MariaDB at `db` and Redis at `redis`. The app comes from the checkout mounted at
# /tmp/dockethand rather than from GitHub, so the commit under test is the one installed.
set -euo pipefail

site=getapp.localhost

# The checkout belongs to the runner's user, not to frappe.
git config --global --add safe.directory '*'

bench set-config -g db_host db
bench set-config -gp db_port 3306
bench set-config -g redis_cache redis://redis:6379
bench set-config -g redis_queue redis://redis:6379
bench set-config -g redis_socketio redis://redis:6379

bench get-app /tmp/dockethand
test -d apps/dockethand/.git
grep -qx dockethand sites/apps.txt

bench new-site "$site" \
	--mariadb-user-host-login-scope='%' \
	--db-root-username=root \
	--db-root-password="$DB_ROOT_PASSWORD" \
	--admin-password="$ADMIN_PASSWORD" \
	--install-app erpnext
bench --site "$site" install-app dockethand

apps=$(bench --site "$site" list-apps)
echo "$apps"
grep -q '^dockethand[[:space:]]' <<<"$apps"
jq -e 'keys | any(startswith("dockethand"))' sites/assets/assets.json >/dev/null \
	|| { echo "bench get-app built no Dockethand assets" >&2; exit 1; }
workspace=$(bench --site "$site" execute frappe.db.exists --args '["Workspace", "Dockethand usage"]')
# bench execute prints the name it found, or nothing when there is none.
grep -qx 'Dockethand usage' <<<"$workspace" || { echo "No Dockethand usage workspace: $workspace" >&2; exit 1; }
env/bin/python /tmp/dockethand/.github/scripts/site_facts.py installed "$site"
echo "Dockethand is installed on $site with bench get-app"
