// The checklist at the top of the form: what is still needed before people can use Dockethand
// (dockethand.readiness.missing_pieces). It uses the form's own intro message, so it follows the
// Desk theme. Desk clears that message before every refresh (on load and after a save), so the last
// answer is drawn again at once and replaced when the new one arrives.

const MISSING_PIECES = "dockethand.readiness.missing_pieces";
// The block's text and links differ by colour alone (in the dark theme by hue only), so the links
// carry Desk's underline class: Bootstrap's reboot draws links without one.
const LINK_CLASS = 'class="text-underline"';

frappe.ui.form.on("Dockethand Settings", {
	refresh(frm) {
		if (frm.__dockethand_pieces) show_checklist(frm, frm.__dockethand_pieces);
		const asked = (frm.__dockethand_checklist = (frm.__dockethand_checklist || 0) + 1);
		frappe.call({ method: MISSING_PIECES }).then(
			(r) => {
				// A later refresh asked again; its answer is the one to show.
				if (asked !== frm.__dockethand_checklist) return;
				frm.__dockethand_pieces = (r && r.message) || [];
				show_checklist(frm, frm.__dockethand_pieces);
			},
			() => {
				// frappe.call has already reported the error. The last answer may be out of date (the
				// site may be complete now), so a failed call shows no checklist rather than a stale one.
				if (asked !== frm.__dockethand_checklist) return;
				frm.__dockethand_pieces = null;
				show_checklist(frm, []);
			}
		);
	},
});

function show_checklist(frm, pieces) {
	if (!pieces.length) {
		frm.set_intro("");
		return;
	}
	// set_intro returns nothing; the block it draws is kept on the form.
	frm.set_intro(checklist_html(frm, pieces), "yellow");
	if (!frm.$intro_message) return;
	frm.$intro_message.on("click", "a[data-field]", (event) => {
		// Handled here, so Desk's router does not route the link to the page that is already open.
		event.preventDefault();
		event.stopPropagation();
		frm.scroll_to_field(event.currentTarget.dataset.field);
	});
}

function checklist_html(frm, pieces) {
	const escape = frappe.utils.escape_html;
	// Field links point at this form, so they stay ordinary keyboard-reachable links without
	// changing the address; the click handler scrolls to the field instead.
	const here = `/desk/${frappe.router.slug(frm.doctype)}`;
	const items = pieces
		.map((piece) => {
			const fix = piece.fix || {};
			let link = "";
			if (fix.field) {
				link = `<a href="${escape(here)}" data-field="${escape(fix.field)}" ${LINK_CLASS}>${escape(
					fix.label
				)}</a>`;
			} else if (fix.doctype) {
				const href = `/desk/${frappe.router.slug(fix.doctype)}`;
				link = `<a href="${escape(href)}" ${LINK_CLASS}>${escape(fix.label)}</a>`;
			}
			return `<li>${escape(piece.message)} ${link}</li>`;
		})
		.join("");
	return (
		`<p class="mb-1">${escape(__("Before people can use Dockethand:"))}</p>` +
		`<ul class="mb-0 pl-4">${items}</ul>`
	);
}
