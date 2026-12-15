#!/usr/bin/env bash
# Runs Dockethand's security check on one site of the Compose stack and prints its output.
#   .github/scripts/security-check.sh SITE [--every-check AT_LEAST]
# Fails when the check exits non-zero. With --every-check it also fails unless the last line says
# that every check passed ("N of N checks passed" and nothing skipped), N is at least AT_LEAST, and no
# line starts with FAIL, which is what the demo site must show. The floor catches a check run that
# shrinks, such as checks that stop being collected.
#
# The job has no model key, and send_message refuses with not_configured before it looks at whose
# conversation a message is for, so the checks that another user is refused would see not_configured
# instead of not_found. Replay lets Dockethand answer without a key, so the check runs in replay mode;
# replay is put back as it was afterwards.
set -uo pipefail

site=$1
mode=${2:-}
at_least=${3:-}
out=$(mktemp)

bench() {
	docker compose -f docker/compose.yaml exec -T backend bench --site "$site" "$@"
}

if bench dockethand-replay status | grep -q 'Replay is on\b'; then
	was_on=1
else
	was_on=0
	bench dockethand-replay on || exit 1
fi

bench execute dockethand.checks.security.run | tee "$out"
status=${PIPESTATUS[0]}

if [ "$was_on" = 0 ]; then
	bench dockethand-replay off || exit 1
fi

if [ "$status" -ne 0 ]; then
	echo "::error::The security check on $site exited $status"
	exit 1
fi

if [ "$mode" = "--every-check" ]; then
	if ! [[ $at_least =~ ^[0-9]+$ ]]; then
		echo "::error::--every-check needs the least number of checks"
		exit 2
	fi
	last=$(grep -v '^[[:space:]]*$' "$out" | tail -n 1)
	if ! [[ $last =~ ^([0-9]+)\ of\ ([0-9]+)\ checks\ passed$ ]] || [ "${BASH_REMATCH[1]}" != "${BASH_REMATCH[2]}" ]; then
		echo "::error::The security check on $site did not end with every check passed: $last"
		exit 1
	fi
	if [ "${BASH_REMATCH[2]}" -lt "$at_least" ]; then
		echo "::error::The security check on $site ran ${BASH_REMATCH[2]} checks, fewer than the $at_least it must run"
		exit 1
	fi
	if grep -q '^FAIL' "$out"; then
		echo "::error::The security check on $site printed a FAIL line"
		exit 1
	fi
fi
