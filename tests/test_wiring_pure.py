"""The Frappe-free parts of the wiring: failure messages, starter prompts, storage codec, defaults."""

import json
from pathlib import Path

import pytest

from dockethand import hooks
from dockethand.agent import anthropic_client, openai_client
from dockethand.agent.llm import Message, TextBlock, ToolCallBlock, ToolResultBlock
from dockethand.agent.loop import FAILURE_CODES
from dockethand.codec import apply_event, decode_message, dumps, encode_message, new_snapshot
from dockethand.defaults import (
	DEFAULT_DOCTYPES,
	DEFAULT_MODELS,
	DEFAULT_REPORTS,
	KEY_ENVIRONMENT,
	NEVER_ALLOWED,
	PROVIDERS,
	resolve_model,
)
from dockethand.failures import failure_message
from dockethand.starter_prompts import Needs, page_prompts, role_prompts, select_prompts

PACKAGE = Path(__file__).resolve().parent.parent / "dockethand"


# Failure messages


def test_every_failure_code_has_its_own_sentence() -> None:
	messages = {code: failure_message(code) for code in FAILURE_CODES}
	assert all(text.endswith(".") and "!" not in text for text in messages.values())
	# Only an unknown code falls back to the internal sentence.
	others = {code: text for code, text in messages.items() if code != "internal"}
	assert failure_message("internal") not in others.values()
	assert len(set(others.values())) == len(others)


def test_unknown_code_reads_as_an_unexpected_error() -> None:
	assert failure_message("something_new") == failure_message("internal")
	assert failure_message(None) == failure_message("internal")


def test_not_configured_points_at_dockethand_settings() -> None:
	assert "Dockethand Settings" in failure_message("not_configured")


@pytest.mark.parametrize("retry_after", [None, 0.5, 30, 90])
def test_a_short_rate_limit_says_try_again_in_a_minute(retry_after: float | None) -> None:
	assert failure_message("rate_limited", retry_after).endswith("Try again in a minute.")


def test_a_longer_rate_limit_names_the_minutes() -> None:
	assert "in 5 minutes" in failure_message("rate_limited", 270)


@pytest.mark.parametrize(
	("retry_after", "wait"),
	[(3600, "an hour"), (5000, "an hour"), (7 * 3600 + 1000, "7 hours"), (19 * 3600, "19 hours")],
)
def test_a_used_up_daily_limit_gives_hours_not_a_clock_time(retry_after: float, wait: str) -> None:
	text = failure_message("rate_limited", retry_after)
	assert "Today's free usage limit" in text
	assert f"resets in about {wait};" in text
	assert "overnight" not in text
	assert ":" not in text


def test_a_stopped_answer_says_it_will_not_be_remembered() -> None:
	assert "won't remember this answer" in failure_message("stopped")


# Starter prompts


def anything(needs: Needs) -> bool:
	return True


DEMO_ROLES = {
	"director": ["System Manager", "Accounts Manager", "Projects Manager", "Dockethand User"],
	"project_manager": ["Projects Manager", "Projects User", "Sales User", "Purchase User", "Stock User"],
	"purchasing": [
		"Purchase Manager",
		"Purchase User",
		"Purchase Master Manager",
		"Stock User",
		"Item Manager",
	],
	"supervisor": ["Manufacturing User", "Stock User", "Dockethand User"],
}


# The demo site's prompts, in order, as the replay script, the rehearsal and the smoke test expect.
DEMO_PROMPTS = {
	"director": [
		"Which projects are over budget or running late?",
		"Who owes us money more than 30 days overdue?",
		"Quote Coastal Developments for 12 PF-18 frames plus delivery, valid 30 days.",
	],
	"project_manager": [
		"Which projects are over budget or running late?",
		"Can we build 20 PF-18 portal frames this week? What are we short of?",
		"Quote Coastal Developments for 12 PF-18 frames plus delivery, valid 30 days.",
	],
	"purchasing": [
		"What do we need to reorder?",
		"Have bolt prices from Pacific Fasteners gone up?",
		"Order 2,000 M20 bolts from our usual supplier at the last price.",
	],
	"supervisor": [
		"How much 310UB40 do we have and where?",
		"Can we build 20 PF-18 portal frames this week? What are we short of?",
		"Which purchase orders are late?",
	],
}


@pytest.mark.parametrize("user", DEMO_ROLES)
def test_each_demo_user_keeps_the_demo_prompts_for_their_job(user: str) -> None:
	assert role_prompts(DEMO_ROLES[user], demo=True, can_answer=anything) == DEMO_PROMPTS[user]


def test_the_supervisor_is_never_offered_receivables() -> None:
	# The supervisor cannot read receivables, so is never offered the question.
	for demo in (True, False):
		assert not any(
			"owes" in text for text in role_prompts(DEMO_ROLES["supervisor"], demo=demo, can_answer=anything)
		)


def test_a_demo_user_with_no_known_role_gets_the_demo_fallback() -> None:
	assert role_prompts(["Dockethand User"], demo=True, can_answer=anything) == [
		"How much 310UB40 do we have and where?",
		"What is arriving this week?",
		"Which work orders are in progress?",
	]


@pytest.mark.parametrize("demo", [True, False])
def test_a_user_with_no_known_role_still_gets_prompts(demo: bool) -> None:
	assert len(role_prompts(["Dockethand User"], demo=demo, can_answer=anything)) == 3


@pytest.mark.parametrize(
	("roles", "first"),
	[
		(["Accounts User"], "Who owes us money more than 30 days overdue?"),
		(["Projects User"], "Which projects are over budget or running late?"),
		(["Purchase User"], "Which purchase orders are late?"),
		(["Sales User"], "Which sales orders are still to be delivered?"),
		(["Manufacturing User"], "Which work orders are in progress?"),
		(["Stock User"], "What do we need to reorder?"),
	],
)
def test_a_plain_site_follows_erpnexts_own_roles(roles: list[str], first: str) -> None:
	assert role_prompts(roles, demo=False, can_answer=anything)[0] == first


@pytest.mark.parametrize("demo", [True, False])
@pytest.mark.parametrize("doctype", ["Batch", "Item", "Project", "Sales Invoice", "Work Order"])
def test_form_pages_get_two_prompts_about_the_record(doctype: str, demo: bool) -> None:
	assert len(page_prompts(doctype, "form", demo=demo, can_answer=anything)) == 2


def test_lists_and_other_doctypes_get_no_page_prompts() -> None:
	assert page_prompts("Item", "list", demo=True, can_answer=anything) == []
	assert page_prompts("Customer", "form", demo=True, can_answer=anything) == []
	assert page_prompts(None, demo=False, can_answer=anything) == []


@pytest.mark.parametrize("demo", [True, False])
def test_page_prompts_come_first_and_are_labelled(demo: bool) -> None:
	chosen = select_prompts(
		DEMO_ROLES["supervisor"], {"view": "form", "doctype": "Item"}, demo=demo, can_answer=anything
	)
	assert [prompt["kind"] for prompt in chosen] == ["page", "page", "role", "role", "role"]
	assert select_prompts(DEMO_ROLES["supervisor"], None, demo=demo, can_answer=anything)[0]["kind"] == "role"


# Storage codec


def test_stored_message_round_trips_with_raw_key_order_and_nested_extra_content() -> None:
	raw = {
		"role": "assistant",
		"tool_calls": [
			{
				"type": "function",
				"id": "call_1",
				"function": {"name": "get_stock_levels", "arguments": '{"item":"310UB40"}'},
				"extra_content": {"google": {"thought_signature": "c2lnbmF0dXJl/+=="}},
			}
		],
		"content": "Checking — 310UB40 ✓",
		"extra_content": {"zeta": 1, "alpha": {"y": 2, "b": 3}},
	}
	message = Message(
		"assistant",
		(TextBlock("Checking — 310UB40 ✓"), ToolCallBlock("call_1", "get_stock_levels", {"item": "310UB40"})),
		raw=raw,
	)
	payload = encode_message(message)
	# Written once, never re-serialised: the raw part is the provider's JSON in the order it came.
	assert json.dumps(raw, ensure_ascii=False) in payload
	back = decode_message(payload)
	assert back == message
	assert list(back.raw) == ["role", "tool_calls", "content", "extra_content"]
	assert list(back.raw["extra_content"]) == ["zeta", "alpha"]
	assert list(back.raw["extra_content"]["alpha"]) == ["y", "b"]
	assert encode_message(back) == payload


def test_tool_results_round_trip() -> None:
	message = Message("user", (ToolResultBlock("call_1", {"rows": [1, 2]}, is_error=True),))
	assert decode_message(encode_message(message)) == message


def test_dumps_keeps_order_and_non_ascii() -> None:
	assert dumps({"b": 1, "a": "Māori"}) == '{"b":1,"a":"Māori"}'


def test_snapshot_follows_text_resets_and_activity() -> None:
	snapshot = new_snapshot()
	events = [
		{"seq": 1, "type": "turn_started"},
		{"seq": 2, "type": "text_delta", "text": "Checking"},
		{"seq": 3, "type": "activity", "call_id": "c1", "state": "running", "label": "Checking stock"},
		{
			"seq": 4,
			"type": "activity",
			"call_id": "c1",
			"state": "done",
			"label": "Checking stock",
			"summary": "ok",
		},
		{"seq": 5, "type": "text_reset", "text": ""},
		{"seq": 6, "type": "text_delta", "text": "Here"},
	]
	for event in events:
		apply_event(snapshot, event)
	assert snapshot["last_seq"] == 6
	assert snapshot["text"] == "Here"
	assert snapshot["activity"] == [
		{"call_id": "c1", "state": "done", "label": "Checking stock", "summary": "ok"}
	]


# Defaults and hooks


def test_default_models_match_the_clients() -> None:
	assert DEFAULT_MODELS["anthropic"] == anthropic_client.DEFAULT_MODEL
	assert DEFAULT_MODELS["gemini"] == openai_client.GEMINI.default_model
	assert set(DEFAULT_MODELS) == set(PROVIDERS)
	assert set(KEY_ENVIRONMENT) == {"gemini", "anthropic"}


def test_blank_model_means_the_provider_default() -> None:
	assert resolve_model("gemini", "") == "gemini-3.5-flash-lite"
	assert resolve_model("gemini", "  gemini-3.1-flash-lite ") == "gemini-3.1-flash-lite"
	assert resolve_model("scripted", None) == "scripted"


def test_default_allowlists_are_unique_and_never_hold_mail() -> None:
	assert len(set(DEFAULT_DOCTYPES)) == len(DEFAULT_DOCTYPES) == 27
	assert not NEVER_ALLOWED & set(DEFAULT_DOCTYPES)
	assert "BOM Stock Analysis" in DEFAULT_REPORTS
	assert "BOM Stock Report" not in DEFAULT_REPORTS


def test_settings_offers_the_four_providers_with_gemini_by_default() -> None:
	settings = json.loads(
		(PACKAGE / "dockethand" / "doctype" / "dockethand_settings" / "dockethand_settings.json").read_text(
			"utf-8"
		)
	)
	fields = {field["fieldname"]: field for field in settings["fields"]}
	assert fields["provider"]["options"].split("\n") == list(PROVIDERS)
	assert fields["provider"]["default"] == "gemini"
	assert fields["effort"]["default"] == "low"
	assert fields["api_key"]["fieldtype"] == "Password"
	assert "model" in fields and "default" not in fields["model"]


def test_permission_hooks_cover_the_owned_doctypes() -> None:
	owned = {"Dockethand Chat Session", "Dockethand Chat Turn", "Dockethand Action", "Dockethand Tool Log"}
	assert set(hooks.has_permission) == owned
	assert set(hooks.permission_query_conditions) == owned
	assert hooks.after_migrate[0] == "dockethand.settings.ensure_defaults"
	# The install's entry clears a left-over allowlists marker, then runs the same defaults.
	assert hooks.after_install[0] == "dockethand.install.fill_in_settings"


@pytest.mark.parametrize(
	"name",
	[
		"dockethand_chat_session",
		"dockethand_chat_turn",
		"dockethand_chat_message",
		"dockethand_action",
		"dockethand_tool_log",
	],
)
def test_log_doctypes_grant_no_writes_and_hold_model_text_unsanitised(name: str) -> None:
	doctype = json.loads((PACKAGE / "dockethand" / "doctype" / name / f"{name}.json").read_text("utf-8"))
	assert doctype["in_create"] == 1
	assert doctype["track_changes"] == 0
	for permission in doctype["permissions"]:
		assert not any(permission.get(right) for right in ("write", "create", "delete", "submit"))
	for field in doctype["fields"]:
		if field["fieldtype"] == "Long Text":
			assert field.get("ignore_xss_filter") == 1, field["fieldname"]
