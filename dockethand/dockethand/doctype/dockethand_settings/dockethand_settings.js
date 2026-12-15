// The checklist at the top of the form: what still stops anyone asking Dockethand a question
// (dockethand.readiness.missing_pieces). It uses the form's own intro message, so it follows the
// Desk theme, and it is drawn again on every refresh, which Desk runs on load and after a save.

const MISSING_PIECES = "dockethand.readiness.missing_pieces";

frappe.ui.form.on("Dockethand Settings", {
	refresh(frm) {
		const asked = (frm.__dockethand_checklist = (frm.__dockethand_checklist || 0) + 1);
		// A failed call is reported by frappe.call itself, and the form then shows no checklist.
		frappe.call({ method: MISSING_PIECES }).then((r) => {
			// A later refresh asked again; its answer is the one to show.
			if (asked !== frm.__dockethand_checklist) return;
			show_checklist(frm, (r && r.message) || []);
		});
	},
});

function show_checklist(frm, pieces) {
	if (!pieces.length) {
		frm.set_intro("");
		return;
	}
	const $intro = frm.set_intro(checklist_html(pieces), "yellow");
	if (!$intro) return;
	$intro.on("click", "a[data-field]", (event) => {
		event.preventDefault();
		frm.scroll_to_field(event.currentTarget.dataset.field);
	});
}

function checklist_html(pieces) {
	const escape = frappe.utils.escape_html;
	const items = pieces
		.map((piece) => {
			const fix = piece.fix || {};
			let link = "";
			if (fix.field) {
				link = `<a href="#" data-field="${escape(fix.field)}">${escape(fix.label)}</a>`;
			} else if (fix.doctype) {
				const href = `/desk/${frappe.router.slug(fix.doctype)}`;
				link = `<a href="${escape(href)}">${escape(fix.label)}</a>`;
			}
			return `<li>${escape(piece.message)} ${link}</li>`;
		})
		.join("");
	return (
		`<p class="mb-1">${escape(__("Dockethand can't answer questions yet:"))}</p>` +
		`<ul class="mb-0 pl-4">${items}</ul>`
	);
}
