// The checklist on the Dockethand Settings form (dockethand_settings.js), run against stand-ins for
// the Desk names it uses. Run with `node --test "tests/js/*.test.mjs"`.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SCRIPT = readFileSync(
	new URL(
		"../../dockethand/dockethand/doctype/dockethand_settings/dockethand_settings.js",
		import.meta.url
	),
	"utf8"
);

// The handler does not return its call, so Desk never waits for it; let the call's answer arrive.
const settle = () => new Promise((resolve) => setImmediate(resolve));

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

function load(answers) {
	const handlers = {};
	const calls = [];
	const frappe = {
		ui: { form: { on: (doctype, events) => (handlers[doctype] = events) } },
		utils: { escape_html: (text) => String(text).replace(/[&<>"']/g, (c) => ESCAPES[c]) },
		router: { slug: (name) => name.toLowerCase().replace(/ /g, "-") },
		call(opts) {
			calls.push(opts);
			return answers.shift();
		},
	};
	// Desk evaluates a doctype's script with `new Function`, so its top level is a function body.
	vm.runInNewContext(`(function () {${SCRIPT}\n})()`, { frappe, __: (text) => text });
	return { events: handlers["Dockethand Settings"], calls };
}

function fake_form() {
	const intros = [];
	const listeners = [];
	const scrolled = [];
	return {
		intros,
		listeners,
		scrolled,
		set_intro(html, color) {
			intros.push({ html, color });
			if (!html) return undefined;
			return { on: (event, selector, fn) => listeners.push({ event, selector, fn }) };
		},
		scroll_to_field(fieldname) {
			scrolled.push(fieldname);
		},
	};
}

const PIECES = [
	{
		code: "no_key",
		message: "No API key is set for Gemini. Enter one in API key below.",
		fix: { label: "Go to API key", field: "api_key" },
	},
	{
		code: "no_users",
		message: "No one can use Dockethand yet.",
		fix: { label: "Open the user list", doctype: "User" },
	},
];

test("missing pieces are listed in the form's yellow intro, each with where to fix it", async () => {
	const { events, calls } = load([Promise.resolve({ message: PIECES })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	assert.equal(calls[0].method, "dockethand.readiness.missing_pieces");
	const [{ html, color }] = frm.intros;
	assert.equal(color, "yellow");
	assert.match(html, /<p class="mb-1">Dockethand can&#39;t answer questions yet:<\/p>/);
	assert.match(html, /No API key is set for Gemini\. Enter one in API key below\./);
	assert.match(html, /<a href="#" data-field="api_key">Go to API key<\/a>/);
	assert.match(html, /<a href="\/desk\/user">Open the user list<\/a>/);
	assert.equal((html.match(/<li>/g) || []).length, 2);
});

test("a field link scrolls to its field", async () => {
	const { events } = load([Promise.resolve({ message: PIECES })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	const [listener] = frm.listeners;
	assert.equal(listener.selector, "a[data-field]");
	let prevented = false;
	listener.fn({
		preventDefault: () => (prevented = true),
		currentTarget: { dataset: { field: "api_key" } },
	});
	assert.equal(prevented, true);
	assert.deepEqual(frm.scrolled, ["api_key"]);
});

test("nothing missing clears the intro", async () => {
	const { events } = load([Promise.resolve({ message: [] })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	assert.deepEqual(frm.intros, [{ html: "", color: undefined }]);
});

test("text from the server is escaped", async () => {
	const piece = {
		code: "x",
		message: "<img src=x onerror=alert(1)>",
		fix: { label: "<b>go</b>", field: 'a" onclick="x' },
	};
	const { events } = load([Promise.resolve({ message: [piece] })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	const [{ html }] = frm.intros;
	assert.doesNotMatch(html, /<img|<b>|" onclick/);
	assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
});

test("only the latest refresh's answer is shown", async () => {
	let finish_first;
	const first = new Promise((resolve) => (finish_first = resolve));
	const { events } = load([first, Promise.resolve({ message: [] })]);
	const frm = fake_form();
	events.refresh(frm);
	events.refresh(frm);
	await settle();
	finish_first({ message: PIECES });
	await settle();
	assert.deepEqual(frm.intros, [{ html: "", color: undefined }]);
});
