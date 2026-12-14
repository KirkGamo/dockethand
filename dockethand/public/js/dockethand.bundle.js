// Loaded on every Desk page, so it stays small: it adds the launchers, binds Ctrl+J, and fetches
// the panel bundle the first time Dockethand is opened.
//
// Desk v16 has no navbar. Dockethand has two entry points that share one handler and one state: a
// row in the sidebar's band beside Search and Notification, and a button in the dock's utilities
// for when the dock is pinned, the sidebar is collapsed or the page hides the sidebar.

import { GLYPH_SVG } from "./dockethand/glyph";
import { full_page_route, return_key, return_path } from "./dockethand/routes";

const PANEL_BUNDLE = "dockethand_panel.bundle.js";
const DRAWER_ID = "fm-drawer";
const LAUNCHER_CLASS = "fm-launcher";

frappe.provide("dockethand");

dockethand.is_available = function () {
	// The server only sends boot data to users who may use Dockethand.
	return Boolean(frappe.boot.dockethand && frappe.boot.dockethand.enabled);
};

let panel_loading = null;

function load_panel() {
	if (dockethand.panel) return Promise.resolve(dockethand.panel);
	if (!panel_loading) {
		// frappe.require resolves even when the script fails to load, so check what it left.
		panel_loading = frappe.require(PANEL_BUNDLE).then(() => {
			panel_loading = null;
			if (!dockethand.panel) throw new Error("Dockethand panel bundle did not load");
			return dockethand.panel;
		});
	}
	return panel_loading;
}

dockethand.toggle = function () {
	return load_panel()
		.then((panel) => panel.toggle())
		.catch(show_open_error);
};

// Open the panel (the workspace's "Ask Dockethand" block), and optionally send a prompt in it as the
// empty state's starter prompts do.
dockethand.open = function () {
	return load_panel()
		.then((panel) => panel.open())
		.catch(show_open_error);
};

dockethand.ask = function (text) {
	return load_panel()
		.then((panel) => panel.ask(text))
		.catch(show_open_error);
};

// The full-page view (/desk/dockethand, a Desk page shipped by the app). Its page script calls this
// once, with the page's wrapper; the panel bundle draws it.
dockethand.show_page = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Dockethand"),
		single_column: true,
	});
	if (!dockethand.is_available()) {
		const note = document.createElement("p");
		note.className = "text-muted";
		note.textContent = __(
			"Dockethand is turned off. Ask an administrator to turn it on in Dockethand Settings."
		);
		page.main.get(0).append(note);
		return Promise.resolve();
	}
	return load_panel()
		.then((panel) => panel.mount_page(page))
		.catch(show_open_error);
};

// The drawer's expand control: the same conversation on the full page.
dockethand.open_full_page = function (session) {
	return frappe.set_route(full_page_route(session));
};

// The page before the full page, for its "Open in side panel" (store.leave_page). Kept for this
// tab only, and per user.
function remember_return_path() {
	const path = window.location.pathname + window.location.search;
	if (!return_path(path)) return;
	try {
		sessionStorage.setItem(return_key(frappe.session.user), path);
	} catch {
		// Without storage "Open in side panel" goes to the Desk home.
	}
}

function show_open_error(error) {
	console.error(error);
	frappe.show_alert({
		message: __("Couldn't open Dockethand. Reload the page and try again."),
		indicator: "red",
	});
}

dockethand.launchers = function () {
	return Array.from(document.querySelectorAll(`.${LAUNCHER_CLASS}`));
};

function is_open() {
	return Boolean(dockethand.panel && dockethand.panel.is_open());
}

function sync_launcher(button) {
	button.setAttribute("aria-expanded", String(is_open()));
	// Only point at the drawer once it exists.
	if (document.getElementById(DRAWER_ID)) button.setAttribute("aria-controls", DRAWER_ID);
}

// The panel calls this whenever it opens or closes.
dockethand.set_launcher_state = function () {
	dockethand.launchers().forEach(sync_launcher);
};

// Where focus goes when the panel closes: a launcher on screen, otherwise whatever had focus
// before the panel opened.
dockethand.launcher_for_focus = function () {
	return dockethand.launchers().find((button) => button.offsetParent !== null) || null;
};

function shortcut_label() {
	return frappe.ui.keys.get_shortcut_label("ctrl+j");
}

// Both entry points carry the same accessible name and shortcut. The sidebar drops aria-label
// from its rows when it expands, so the row's visible shortcut is hidden from assistive tech and
// its text alone ("Dockethand") names it.
function prepare_button(button) {
	button.setAttribute("aria-label", __("Dockethand"));
	button.setAttribute("aria-keyshortcuts", "Control+J");
	button.addEventListener("click", () => dockethand.toggle());
	sync_launcher(button);
	return button;
}

function make_sidebar_row() {
	const row = document.createElement("div");
	row.className = "sidebar-item-container fm-launcher-item";
	row.innerHTML = `
		<div class="standard-sidebar-item">
			<button type="button" class="btn-reset item-anchor ${LAUNCHER_CLASS}">
				<span class="sidebar-item-icon fm-launcher__mark" aria-hidden="true">${GLYPH_SVG}</span>
				<span class="sidebar-item-label"></span>
				<span class="sidebar-item-suffix" aria-hidden="true"><span class="keyboard-shortcut"></span></span>
			</button>
		</div>`;
	row.querySelector(".sidebar-item-label").textContent = __("Dockethand");
	row.querySelector(".keyboard-shortcut").textContent = shortcut_label();
	prepare_button(row.querySelector("button"));
	return row;
}

// The markup of Desk's own dock utilities (frappe.ui.Dock.make_utility).
function make_dock_button() {
	const button = document.createElement("button");
	button.type = "button";
	button.className = `dock-item ${LAUNCHER_CLASS} fm-launcher--dock`;
	button.innerHTML = `<span class="dock-item-icon"><span class="fm-launcher__mark" aria-hidden="true">${GLYPH_SVG}</span></span>`;
	prepare_button(button);
	new frappe.ui.Tooltip(button, {
		text: __("Dockethand ({0})", [shortcut_label()]),
		side: "right",
		delay: 0,
		offset: 10,
		class: "es-tooltip--plain",
	});
	return button;
}

// The band and the dock are each filled once, after `sidebar_setup`; add to each only once.
function add_launchers() {
	const band = document.querySelector(".body-sidebar .standard-items-band");
	if (band && !band.querySelector(`.${LAUNCHER_CLASS}`)) band.append(make_sidebar_row());

	const utilities = document.querySelector("#desk-dock .dock-utilities");
	if (utilities && !utilities.querySelector(`.${LAUNCHER_CLASS}`)) {
		utilities.append(make_dock_button());
	}
}

// As Flow matches its own key: by the character when it is plain ASCII, otherwise by the
// physical key, so layouts where J types something else still work.
function is_toggle_key(event) {
	if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return false;
	return /^[!-~]$/.test(event.key || "")
		? event.key.toLowerCase() === "j"
		: event.code === "KeyJ";
}

// Capture phase, so Dockethand owns Ctrl+J everywhere, including the form's "Jump to field" and the
// browser's downloads shortcut.
function bind_shortcut() {
	window.addEventListener(
		"keydown",
		(event) => {
			if (!is_toggle_key(event) || event.isComposing) return;
			event.preventDefault();
			event.stopPropagation();
			dockethand.toggle();
		},
		true
	);
	frappe.ui.keys.standard_shortcuts.push({
		shortcut: "ctrl+j",
		description: __("Open or close Dockethand"),
	});
}

$(document).on("app_ready", () => {
	if (!dockethand.is_available()) return;
	bind_shortcut();
	add_launchers();
	remember_return_path();
	// The sidebar and its dock fill in their utilities after announcing themselves.
	$(document).on("sidebar_setup page-change", () => setTimeout(add_launchers, 0));
	$(document).on("page-change", () => setTimeout(remember_return_path, 0));
});
