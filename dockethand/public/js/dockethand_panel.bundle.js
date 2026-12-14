// The Dockethand panel, loaded by dockethand.bundle.js the first time Dockethand is opened. It draws both
// the drawer and the full-page view; the two share one store, so they show one conversation.

import { createApp } from "vue";
import Panel from "./dockethand/Panel.vue";
import FullPage from "./dockethand/FullPage.vue";
import { leave_page } from "./dockethand/store.js";

frappe.provide("dockethand");

function mount() {
	const host = document.createElement("div");
	host.className = "fm-host";
	document.body.append(host);

	const app = createApp(Panel);
	app.config.globalProperties.__ = window.__;
	const vm = app.mount(host);

	return {
		open: () => vm.open(),
		close: () => vm.close(),
		toggle: () => vm.toggle(),
		ask: (text) => vm.ask(text),
		is_open: () => vm.state.open,
		mount_page,
	};
}

let page_vm = null;

// The full page, once: Desk keeps a page's element for the rest of the session and shows it again.
function mount_page(page) {
	if (page_vm) return page_vm;
	page.set_secondary_action(__("Open in side panel"), () => leave_page());
	const host = document.createElement("div");
	host.className = "fm-page-host";
	page.main.get(0).append(host);
	const app = createApp(FullPage);
	app.config.globalProperties.__ = window.__;
	page_vm = app.mount(host);
	dockethand.page_focus = () => page_vm.focus_input();
	return page_vm;
}

if (!dockethand.panel) {
	dockethand.panel = mount();
	// The drawer exists now, so the launchers can point at it.
	dockethand.set_launcher_state();
}
