#!/usr/bin/env bash
# Installs the previous release the way the install guide's section 2 does, makes the changes an
# administrator would, then moves the app to the commit under test with section 10's steps and checks
# the site. Runs inside the frappe/erpnext image (bench-common.sh). The workflow tags the commit under
# test as ci-under-test in the checkout, which plays the part of the upstream repository.
#   .github/scripts/upgrade.sh SITE FROM_TAG
set -euo pipefail
source /tmp/dockethand/.github/scripts/bench-common.sh

site=$1
from=$2
target=ci-under-test

echo "::group::Get Dockethand $from and install it"
configure_bench
bench get-app --branch "$from" "$checkout"
bench exclude-app dockethand
new_erpnext_site "$site"
bench --site "$site" install-app dockethand
installed=$(git -C apps/dockethand describe --tags)
[ "$installed" = "$from" ] || { echo "::error::Installed $installed, not $from"; exit 1; }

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

stage "A second migrate changes nothing"
facts lifecycle_facts.py fingerprint "$site" >/tmp/after-upgrade.json
bench --site "$site" migrate
facts lifecycle_facts.py fingerprint "$site" >/tmp/after-second-migrate.json
if ! diff -u /tmp/after-upgrade.json /tmp/after-second-migrate.json; then
	echo "::error::The second migrate changed what the diff above shows"
	exit 1
fi
cat /tmp/after-second-migrate.json

stage "The administrator's changes survived and the new release's pieces are there"
facts lifecycle_facts.py customised "$site" || { echo "::error::The upgrade lost an administrator's change"; exit 1; }
facts site_facts.py installed "$site"
facts site_facts.py plain "$site"

stage "Security check on the upgraded site"
SECURITY_CHECK_IN_BENCH=1 bash "$scripts/security-check.sh" "$site" "$PLAIN_SITE_SECURITY_CHECKS" "$DEMO_SITE_SECURITY_CHECKS"
echo "::endgroup::"
echo "Dockethand $from on $site upgraded to $(git -C apps/dockethand rev-parse --short HEAD)"
