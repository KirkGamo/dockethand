// Desk links the panel may show (routes.js). Run with `node --test "tests/js/*.test.mjs"`.

import { test } from "node:test";
import assert from "node:assert/strict";

import {
	doc_route,
	full_page_route,
	full_page_session,
	is_full_page,
	page_context,
	return_key,
	return_path,
	safe_desk_route,
} from "../../dockethand/public/js/dockethand/routes.js";

test("the full page is /desk/dockethand, with a link per conversation", () => {
	assert.deepEqual(full_page_route("ses_0123456789abcdef"), [
		"dockethand",
		"ses_0123456789abcdef",
	]);
	assert.deepEqual(full_page_route(null), ["dockethand"]);
	// Only a session id goes into the route.
	assert.deepEqual(full_page_route("../item"), ["dockethand"]);
	assert.equal(is_full_page(["dockethand"]), true);
	assert.equal(is_full_page(["dockethand", "ses_x1"]), true);
	assert.equal(is_full_page(["Form", "Item", "dockethand"]), false);
	assert.equal(is_full_page(null), false);
	assert.equal(
		full_page_session(["dockethand", "ses_0123456789abcdef"]),
		"ses_0123456789abcdef"
	);
	assert.equal(full_page_session(["dockethand"]), null);
	assert.equal(full_page_session(["dockethand", "turn_x"]), null);
	assert.equal(full_page_session(["dockethand", "ses_<x>"]), null);
	assert.equal(full_page_session(["List", "Item", "ses_x"]), null);
});

test("going back from the full page returns to the last Desk page, never to itself", () => {
	assert.equal(return_path("/desk/purchase-order/PO-1"), "/desk/purchase-order/PO-1");
	assert.equal(
		return_path("/desk/stock/item?item_group=Steel"),
		"/desk/stock/item?item_group=Steel"
	);
	assert.equal(return_path("/desk/dockethand"), null);
	assert.equal(return_path("/desk/dockethand/ses_x1"), null);
	assert.equal(return_path("/desk/tasman-ridge/dockethand/ses_x1"), null);
	assert.equal(return_path("https://elsewhere.example.com/desk"), null);
	assert.equal(return_path("/login"), null);
	assert.equal(return_path(null), null);
	assert.equal(return_key("kiri@example.com"), "dockethand:return:kiri@example.com");
});

test("the full page itself is not a page context for Dockethand", () => {
	// The store sends no page from the full page; page_context still reads it as "other".
	assert.equal(page_context(["dockethand", "ses_x1"], "/desk/dockethand/ses_x1").view, "other");
});

test("paths inside Desk are kept", () => {
	for (const path of ["/desk", "/desk/item", "/desk/item?item_group=Steel", "/desk/bin#x"]) {
		assert.equal(safe_desk_route(path), path);
	}
	assert.equal(
		safe_desk_route("https://erp.example.com/desk/item", "https://erp.example.com"),
		"/desk/item"
	);
});

test("dot segments, control characters and other places are refused", () => {
	for (const path of [
		"/desk/./item",
		"/desk/.",
		"/desk/..",
		"/desk/../api/method/x",
		"/desk/%2e/item",
		"/desk/%2E%2E/api",
		"/desk/item%00",
		"/desk/item%0a",
		"/desk/item%0d%0aSet-Cookie:x",
		"/desk/item%7f",
		"/desk/item%c2%85",
		"/desk/item\u0007",
		"/desk/%5c%5cevil.example.com",
		"/desk//evil.example.com",
		"/deskx",
		"/api/method/x",
		"//evil.example.com/desk",
		"https://evil.example.com/desk/item",
		"javascript:alert(1)",
		"/desk/%zz",
		null,
		42,
	]) {
		assert.equal(safe_desk_route(path, "https://erp.example.com"), null, String(path));
	}
});

test("record routes are built from refs and encoded", () => {
	assert.equal(
		doc_route({ doctype: "Purchase Order", name: "PUR-ORD-2026-00038" }),
		"/desk/purchase-order/PUR-ORD-2026-00038"
	);
	assert.equal(doc_route({ doctype: "Item", name: "../x" }), "/desk/item/..%2Fx");
	assert.equal(doc_route({ doctype: "Item" }), null);
});
