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

// Like Frappe 16's form: `set_intro` returns nothing and keeps the block in `$intro_message`
// (form.js), and Desk clears the message before each refresh (`render_form`).
function fake_form() {
	const frm = {
		doctype: "Dockethand Settings",
		intros: [],
		listeners: [],
		scrolled: [],
		$intro_message: null,
		set_intro(html, color) {
			frm.intros.push({ html, color });
			frm.$intro_message = html
				? { on: (event, selector, fn) => frm.listeners.push({ event, selector, fn }) }
				: null;
		},
		scroll_to_field(fieldname) {
			frm.scrolled.push(fieldname);
		},
		shown() {
			const last = frm.intros[frm.intros.length - 1];
			return last ? last.html : undefined;
		},
	};
	return frm;
}

function deferred() {
	let resolve;
	let reject;
	const promise = new Promise((yes, no) => ((resolve = yes), (reject = no)));
	return { promise, resolve, reject };
}

const PIECES = [
	{
		code: "no_key",
		message: "No API key is set for Gemini. Enter one in API key below.",
		fix: { label: "Go to API key", field: "api_key" },
	},
	{
		code: "no_users",
		message: "Only Administrator can use Dockethand so far.",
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
	assert.match(html, /<p class="mb-1">Before people can use Dockethand:<\/p>/);
	assert.match(html, /No API key is set for Gemini\. Enter one in API key below\./);
	assert.match(
		html,
		/<a href="\/desk\/dockethand-settings" data-field="api_key" class="text-underline">Go to API key<\/a>/
	);
	assert.match(html, /<a href="\/desk\/user" class="text-underline">Open the user list<\/a>/);
	assert.doesNotMatch(html, /href="#"/);
	assert.equal((html.match(/<li>/g) || []).length, 2);
});

test("every link is underlined, so it is not told from the text by colour alone", async () => {
	const { events } = load([Promise.resolve({ message: PIECES })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	const links = frm.shown().match(/<a [^>]*>/g) || [];
	assert.equal(links.length, 2);
	for (const link of links) assert.match(link, / class="text-underline"/);
});

test("a field link scrolls to its field and is kept from Desk's router", async () => {
	const { events } = load([Promise.resolve({ message: PIECES })]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	const [listener] = frm.listeners;
	assert.equal(listener.event, "click");
	assert.equal(listener.selector, "a[data-field]");
	let prevented = false;
	let stopped = false;
	listener.fn({
		preventDefault: () => (prevented = true),
		stopPropagation: () => (stopped = true),
		currentTarget: { dataset: { field: "api_key" } },
	});
	assert.equal(prevented, true);
	assert.equal(stopped, true);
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
	const first = deferred();
	const { events } = load([first.promise, Promise.resolve({ message: [] })]);
	const frm = fake_form();
	events.refresh(frm);
	events.refresh(frm);
	await settle();
	first.resolve({ message: PIECES });
	await settle();
	assert.deepEqual(frm.intros, [{ html: "", color: undefined }]);
});

test("a refresh draws the last answer at once, then the new one when it arrives", async () => {
	const second = deferred();
	const { events } = load([Promise.resolve({ message: PIECES }), second.promise]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	const drawn = frm.shown();
	// Desk clears the message before refresh; the checklist is back before the call answers.
	frm.$intro_message = null;
	events.refresh(frm);
	assert.equal(frm.shown(), drawn);
	assert.ok(frm.$intro_message);
	second.resolve({ message: PIECES.slice(1) });
	await settle();
	assert.doesNotMatch(frm.shown(), /Go to API key/);
	assert.match(frm.shown(), /Open the user list/);
});

test("an empty answer removes the block drawn from the last answer", async () => {
	const second = deferred();
	const { events } = load([Promise.resolve({ message: PIECES }), second.promise]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	events.refresh(frm);
	second.resolve({ message: [] });
	await settle();
	assert.equal(frm.shown(), "");
	assert.equal(frm.$intro_message, null);
});

test("a failed call shows no checklist, not a stale one, and the next refresh draws nothing first", async () => {
	const second = deferred();
	const third = deferred();
	const { events } = load([Promise.resolve({ message: PIECES }), second.promise, third.promise]);
	const frm = fake_form();
	events.refresh(frm);
	await settle();
	events.refresh(frm);
	second.reject(new Error("offline"));
	await settle();
	assert.equal(frm.shown(), "");
	assert.equal(frm.$intro_message, null);
	const drawn = frm.intros.length;
	events.refresh(frm);
	assert.equal(frm.intros.length, drawn);
});
