#!/usr/bin/env bash
# Runs Dockethand's security check on one site of the Compose stack, prints its output and fails
# unless the check exits 0, no line starts with FAIL, and the last line says every check that ran
# passed ("N of N checks passed", then ", M skipped (reason)" when some were skipped).
#   .github/scripts/security-check.sh SITE RAN_AT_LEAST [TOTAL_AT_LEAST]
# N must be at least RAN_AT_LEAST. Without TOTAL_AT_LEAST nothing may be skipped, which is what the
# demo site must show. With it, checks may be skipped but N + M must be at least TOTAL_AT_LEAST, so a
# check cannot vanish from the run, or slip into the skipped ones, unnoticed. With
# SECURITY_CHECK_IN_BENCH=1 it runs bench directly, from a bench directory, instead of in the Compose
# stack's backend container.
set -uo pipefail

site=$1
ran_at_least=${2:-}
total_at_least=${3:-}
# A floor that arrives empty or not a number, such as from a misspelt variable, would make the
# comparisons below error, and an erroring test reads as false, so the check would pass unseen.
if ! [[ $ran_at_least =~ ^[0-9]+$ ]]; then
	echo "::error::RAN_AT_LEAST must be a number, not '$ran_at_least'"
	exit 1
fi
if [ $# -ge 3 ] && ! [[ $total_at_least =~ ^[0-9]+$ ]]; then
	echo "::error::TOTAL_AT_LEAST must be a number when it is passed, not '$total_at_least'"
	exit 1
fi
out=$(mktemp)
run=(docker compose -f docker/compose.yaml exec -T backend)
[ "${SECURITY_CHECK_IN_BENCH:-}" = 1 ] && run=()

"${run[@]}" bench --site "$site" execute dockethand.checks.security.run | tee "$out"
status=${PIPESTATUS[0]}
if [ "$status" -ne 0 ]; then
	echo "::error::The security check on $site exited $status"
	exit 1
fi
if grep -q '^FAIL' "$out"; then
	echo "::error::The security check on $site printed a FAIL line"
	exit 1
fi

last=$(grep -v '^[[:space:]]*$' "$out" | tail -n 1)
if ! [[ $last =~ ^([0-9]+)\ of\ ([0-9]+)\ checks\ passed(,\ ([0-9]+)\ skipped\ \(.+\))?$ ]]; then
	echo "::error::The security check on $site did not end with a summary of checks passed: $last"
	exit 1
fi
passed=${BASH_REMATCH[1]}
ran=${BASH_REMATCH[2]}
skipped=${BASH_REMATCH[4]:-0}

if [ "$passed" != "$ran" ]; then
	echo "::error::On $site only $passed of $ran checks passed"
	exit 1
fi
if [ "$ran" -lt "$ran_at_least" ]; then
	echo "::error::The security check on $site ran $ran checks, fewer than the $ran_at_least it must run"
	exit 1
fi
if [ -z "$total_at_least" ]; then
	if [ "$skipped" -ne 0 ]; then
		echo "::error::The security check on $site skipped some checks ($skipped); none may be skipped here"
		exit 1
	fi
elif [ $((ran + skipped)) -lt "$total_at_least" ]; then
	echo "::error::The security check on $site ran and skipped $((ran + skipped)) checks, fewer than the $total_at_least there are"
	exit 1
fi
