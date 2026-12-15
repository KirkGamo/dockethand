#!/usr/bin/env bash
# Sourced by the scripts that run inside the stock frappe/erpnext image beside MariaDB at `db` and
# Redis at `redis`, with the Dockethand checkout mounted read-only at /tmp/dockethand.

checkout=/tmp/dockethand
scripts=$checkout/.github/scripts

# Points the bench at the database and Redis containers. The checkout belongs to the runner's user,
# not to frappe, so git must be told to trust it before bench can clone from it.
configure_bench() {
	git config --global --add safe.directory '*'
	bench set-config -g db_host db
	bench set-config -gp db_port 3306
	bench set-config -g redis_cache redis://redis:6379
	bench set-config -g redis_queue redis://redis:6379
	bench set-config -g redis_socketio redis://redis:6379
}

# A new site with ERPNext, as a reader of the install guide already has.
new_erpnext_site() {
	bench new-site "$1" \
		--mariadb-user-host-login-scope='%' \
		--db-root-username=root \
		--db-root-password="$DB_ROOT_PASSWORD" \
		--admin-password="$ADMIN_PASSWORD" \
		--install-app erpnext
}

# Runs one command of lifecycle_facts.py or site_facts.py on a site.
facts() {
	local script=$1
	shift
	env/bin/python "$scripts/$script" "$@"
}

# Prints a GitHub Actions group heading, so each stage can be found in the log.
stage() {
	echo "::endgroup::"
	echo "::group::$*"
}
