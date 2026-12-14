// The full-page view at /desk/dockethand. Desk caches this script in the browser, so it only hands
// over to the panel bundle (dockethand.bundle.js, dockethand.show_page), which draws the page.

frappe.pages["dockethand"].on_page_load = function (wrapper) {
	dockethand.show_page(wrapper);
};
