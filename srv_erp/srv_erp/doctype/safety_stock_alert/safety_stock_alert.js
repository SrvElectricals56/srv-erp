frappe.ui.form.on("Safety Stock Alert", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Create Stock Entry (Godown In)"), () => {
			const defaults = { stock_entry_type: "Godown In" };
			if (frm.doc.company) {
				defaults.company = frm.doc.company;
			}
			frappe.new_doc("Stock Entry", defaults, (doc) => {
				const row = frappe.model.add_child(doc, "Stock Entry Detail", "items");
				row.item_code = frm.doc.item_code;
				row.qty = frm.doc.shortage_qty > 0 ? frm.doc.shortage_qty : 1;
			});
		}).addClass("btn-primary");
	},
});
