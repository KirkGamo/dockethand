"""Drop the `allow_submit` column left on the record types allowlist. The tick never did anything
(Dockethand never submits), and Frappe keeps a removed field's column until something drops it."""

import frappe

DOCTYPE = "Dockethand Allowed DocType"
COLUMN = "allow_submit"
# The key Frappe caches a table's column list under (frappe.database.database.get_db_table_columns).
COLUMNS_CACHE = f"table_columns::tab{DOCTYPE}"


def execute() -> None:
	# Read the columns afresh, so a stale cached list neither hides the column nor names a dropped one.
	frappe.client_cache.delete_value(COLUMNS_CACHE)
	if not frappe.db.has_column(DOCTYPE, COLUMN):
		return
	# drop_columns runs through sql_ddl, which commits first: MariaDB commits implicitly on DDL.
	frappe.db.drop_columns(DOCTYPE, [COLUMN])
	frappe.client_cache.delete_value(COLUMNS_CACHE)
