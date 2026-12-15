#!/usr/bin/env bash
# Copies the bench's logs/ folder and every service's output into ci-logs/ for the run's artifact,
# with the run's generated passwords replaced by their names. The logs volume is shared by every
# bench service; it is read through the create-site container, which exists as soon as `up` has
# got that far, running or not. Names the files a password was found in, never the password, and
# removes ci-logs/ altogether if one is still there after replacing.
set -uo pipefail

dest=ci-logs
compose=(docker compose -f docker/compose.yaml)
rm -rf "$dest"
mkdir -p "$dest/services"

container=$("${compose[@]}" ps -aq create-site)
if [ -n "$container" ]; then
	docker cp "$container:/home/frappe/frappe-bench/logs" "$dest/bench-logs" >/dev/null \
		|| echo "Could not copy the bench logs"
else
	echo "No create-site container, so no bench logs"
fi
for service in $("${compose[@]}" config --services); do
	"${compose[@]}" logs --no-color "$service" >"$dest/services/$service.log" 2>&1 || true
done

status=0
for name in ADMIN_PASSWORD DB_ROOT_PASSWORD DEMO_USER_PASSWORD; do
	value=$(grep "^$name=" docker/.env | cut -d= -f2-)
	# The values are 32 hex digits (the env file step checks this), so they are safe in a sed pattern.
	[[ $value =~ ^[0-9a-f]{32}$ ]] || { echo "::error::$name is not a generated value"; status=1; continue; }
	files=$(grep -rlF -- "$value" "$dest" || true)
	if [ -n "$files" ]; then
		echo "$name appeared in these logs and was replaced:"
		echo "$files"
		xargs -d '\n' sed -i "s/$value/[$name]/g" <<<"$files"
	fi
	if grep -rqF -- "$value" "$dest"; then
		echo "::error::$name is still in the logs; they are left out of the artifact"
		status=1
	fi
done
if [ "$status" -ne 0 ]; then
	rm -rf "$dest"
	exit 1
fi
echo "Collected $(find "$dest" -type f | wc -l) log files"
