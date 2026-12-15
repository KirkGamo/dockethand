#!/usr/bin/env bash
# Starts MariaDB, Redis and a container of the stock frappe/erpnext image named `bench`, on one Docker
# network, with throwaway passwords that are masked before anything can print them and passed to later
# steps through GITHUB_ENV. The checkout is mounted read-only at /tmp/dockethand. Scripts then run in
# the bench with `docker exec bench bash /tmp/dockethand/.github/scripts/<script>`.
set -euo pipefail

admin=$(openssl rand -hex 16)
db=$(openssl rand -hex 16)
echo "::add-mask::$admin"
echo "::add-mask::$db"
echo "ADMIN_PASSWORD=$admin" >>"$GITHUB_ENV"
echo "DB_ROOT_PASSWORD=$db" >>"$GITHUB_ENV"

docker network create bench
docker run -d --name db --network bench -e MARIADB_ROOT_PASSWORD="$db" mariadb:11.8 \
	--character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci \
	--skip-character-set-client-handshake --innodb-snapshot-isolation=OFF
docker run -d --name redis --network bench redis:6.2-alpine
ADMIN_PASSWORD=$admin DB_ROOT_PASSWORD=$db docker run -d --name bench --network bench \
	-v "$PWD:/tmp/dockethand:ro" \
	-e ADMIN_PASSWORD -e DB_ROOT_PASSWORD -e PLAIN_SITE_SECURITY_CHECKS -e DEMO_SITE_SECURITY_CHECKS \
	frappe/erpnext:v16.63.0 sleep infinity
for _ in $(seq 60); do
	docker exec db healthcheck.sh --connect --innodb_initialized && exit 0
	sleep 2
done
echo "::error::MariaDB did not start"
docker logs db
exit 1
