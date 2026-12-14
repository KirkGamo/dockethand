"""The Dockethand doctypes must never render stored user or model text as HTML in Desk."""

import json
from pathlib import Path

import pytest

DOCTYPES = Path(__file__).resolve().parent.parent / "dockethand" / "dockethand" / "doctype"

# Desk renders these through the Data formatter, which outputs the value as HTML. Only server-side
# sanitising keeps them safe, so none may switch it off, and the log doctypes do not use them at all.
UNESCAPED = {"Small Text", "Text", "Long Text", "Text Editor", "HTML Editor", "Markdown Editor", "JSON"}
# The Code formatter escapes on display; Data is escaped in list and report view and sanitised on save.
ESCAPED = {"Code"}
LOG_DOCTYPES = {
	"Dockethand Chat Session",
	"Dockethand Chat Turn",
	"Dockethand Chat Message",
	"Dockethand Action",
	"Dockethand Tool Log",
}


def load_doctypes() -> dict[str, dict]:
	docs = {}
	for path in sorted(DOCTYPES.glob("*/*.json")):
		doc = json.loads(path.read_text(encoding="utf-8"))
		docs[doc["name"]] = doc
	return docs


def fields():
	for name, doc in load_doctypes().items():
		for field in doc["fields"]:
			yield name, field


def test_all_eight_doctypes_are_present():
	assert len(load_doctypes()) == 8


@pytest.mark.parametrize(
	("doctype", "fieldname"),
	[
		("Dockethand Chat Turn", "user_text"),
		("Dockethand Chat Turn", "answer_text"),
		("Dockethand Chat Message", "payload"),
		("Dockethand Chat Session", "system_prompt"),
	],
)
def test_stored_text_fields_are_code(doctype, fieldname):
	field = next(f for f in load_doctypes()[doctype]["fields"] if f["fieldname"] == fieldname)
	assert field["fieldtype"] == "Code"
	# Code keeps the longtext column, so the stored bytes are unchanged.
	assert field.get("ignore_xss_filter") == 1


def test_only_escaping_fieldtypes_skip_the_xss_filter():
	offenders = [
		(doctype, field["fieldname"], field["fieldtype"])
		for doctype, field in fields()
		if field.get("ignore_xss_filter") and field["fieldtype"] not in ESCAPED
	]
	assert offenders == []


def test_log_doctypes_hold_no_field_rendered_as_raw_html():
	offenders = [
		(doctype, field["fieldname"], field["fieldtype"])
		for doctype, field in fields()
		if doctype in LOG_DOCTYPES and field["fieldtype"] in UNESCAPED
	]
	assert offenders == []


def test_code_fields_are_not_indexed():
	offenders = [
		(doctype, field["fieldname"])
		for doctype, field in fields()
		if field["fieldtype"] == "Code" and field.get("search_index")
	]
	assert offenders == []


def test_system_prompt_is_readable_by_system_manager_only():
	session = load_doctypes()["Dockethand Chat Session"]
	field = next(f for f in session["fields"] if f["fieldname"] == "system_prompt")
	assert field["permlevel"] == 1
	level_one = [p for p in session["permissions"] if p.get("permlevel") == 1]
	assert [p["role"] for p in level_one] == ["System Manager"]
