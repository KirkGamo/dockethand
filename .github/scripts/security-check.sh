#!/usr/bin/env bash
# Runs Dockethand's security check on one site of the Compose stack and prints its output.
#   .github/scripts/security-check.sh SITE [--every-check]
# Fails when the check exits non-zero. With --every-check it also fails unless the last line says
# that every check passed ("N of N checks passed" and nothing skipped) and no line starts with FAIL,
# which is what the demo site must show.
set -uo pipefail

site=$1
mode=${2:-}
out=$(mktemp)

docker compose -f docker/compose.yaml exec -T backend \
	bench --site "$site" execute dockethand.checks.security.run | tee "$out"
status=${PIPESTATUS[0]}
if [ "$status" -ne 0 ]; then
	echo "::error::The security check on $site exited $status"
	exit 1
fi

if [ "$mode" = "--every-check" ]; then
	last=$(grep -v '^[[:space:]]*$' "$out" | tail -n 1)
	if ! [[ $last =~ ^([0-9]+)\ of\ ([0-9]+)\ checks\ passed$ ]] || [ "${BASH_REMATCH[1]}" != "${BASH_REMATCH[2]}" ]; then
		echo "::error::The security check on $site did not end with every check passed: $last"
		exit 1
	fi
	if grep -q '^FAIL' "$out"; then
		echo "::error::The security check on $site printed a FAIL line"
		exit 1
	fi
fi
