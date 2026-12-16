#!/usr/bin/env bash
# Installs the previous release the way the install guide's section 2 does, makes the changes an
# administrator would, then moves the app to the commit under test with section 10's steps and checks
# the site. Runs inside the frappe/erpnext image (bench-common.sh). The workflow tags the commit under
# test as ci-under-test in the checkout, which plays the part of the upstream repository.
#   .github/scripts/upgrade.sh SITE FROM_TAG
# Once the upgrade itself has run, every check runs and reports even if an earlier one failed, and
# the script fails at the end if any did.
set -euo pipefail
source /tmp/dockethand/.github/scripts/bench-common.sh

site=$1
from=$2
target=ci-under-test
# Taken off the allowlist before `install-app --force`; the security check does not need it.
force_row="Delivery Note"
failed=0
fail() {
	echo "::error::$*"
	failed=1
}
# Whether the allowlist table still has the column of the Allow submit tick, which releases up to
# 0.4.1 had and dockethand.patches.drop_allow_submit drops. A failed bench call stops the script.
has_allow_submit_column() {
	local columns
	columns=$(bench --site "$site" execute frappe.db.describe --args '["Dockethand Allowed DocType"]')
	grep -q '"allow_submit"' <<<"$columns"
}

echo "::group::Get Dockethand $from and install it"
configure_bench
bench get-app --branch "$from" "$checkout"
bench exclude-app dockethand
new_erpnext_site "$site"
bench --site "$site" install-app dockethand
installed=$(git -C apps/dockethand describe --tags)
[ "$installed" = "$from" ] || { echo "::error::Installed $installed, not $from"; exit 1; }
has_allow_submit_column || { echo "::error::$from has no allow_submit column to drop"; exit 1; }

stage "Change the settings as an administrator would"
facts lifecycle_facts.py customise "$site"

# The guide's section 10, word for word but for the tag. `bench restart` is left out: nothing runs
# the bench's processes in this container.
stage "Move to the commit under test with the guide's steps"
(
	cd apps/dockethand
	git fetch --tags upstream
	git checkout "$target"
)
bench setup requirements dockethand
bench build --app dockethand
bench --site "$site" migrate
[ "$(git -C apps/dockethand rev-parse HEAD)" = "$(git -C "$checkout" rev-parse HEAD)" ] \
	|| { echo "::error::apps/dockethand is not at the commit under test"; exit 1; }

stage "The upgrade dropped the allow_submit column"
if has_allow_submit_column; then
	fail "Dockethand Allowed DocType still has the allow_submit column"
fi

stage "Migrate a second time"
facts lifecycle_facts.py fingerprint "$site" >/tmp/after-upgrade.json
bench --site "$site" migrate
facts lifecycle_facts.py fingerprint "$site" >/tmp/after-second-migrate.json

stage "The administrator's changes survived both migrates"
facts lifecycle_facts.py customised "$site" || fail "A migrate lost an administrator's change"

stage "The second migrate changed nothing"
if diff -u /tmp/after-upgrade.json /tmp/after-second-migrate.json; then
	cat /tmp/after-second-migrate.json
else
	fail "The second migrate changed what the diff above shows"
fi

stage "The new release's pieces are there"
facts site_facts.py installed "$site" || fail "The upgraded site is missing a piece of the app"
facts site_facts.py plain "$site" || fail "The upgraded site is missing a piece of the app"

stage "Security check on the upgraded site"
SECURITY_CHECK_IN_BENCH=1 bash "$scripts/security-check.sh" "$site" "$PLAIN_SITE_SECURITY_CHECKS" \
	"$DEMO_SITE_SECURITY_CHECKS" || failed=1

# install-app --force runs the install hooks again on a site that has the app; an allowlist row the
# administrator removed must stay removed.
stage "install-app --force keeps a removed allowlist row removed"
facts lifecycle_facts.py remove-row "$site" "$force_row"
bench --site "$site" install-app dockethand --force
facts lifecycle_facts.py row-gone "$site" "$force_row" || fail "install-app --force put $force_row back on the allowlist"
facts lifecycle_facts.py customised "$site" || fail "install-app --force lost an administrator's change"
echo "::endgroup::"

[ "$failed" = 0 ] || exit 1
echo "Dockethand $from on $site upgraded to $(git -C apps/dockethand rev-parse --short HEAD)"
