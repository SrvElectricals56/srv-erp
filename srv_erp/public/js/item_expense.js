frappe.ui.form.on("Item Expense", {
	setup(frm) {
		frm.set_query("item_code", () => ({
			filters: {
				variant_of: ["in", ["", null]],
			},
		}));
	},

	item_code(frm) {
		const item_code = frm.doc.item_code;
		if (!item_code) {
			return frm.set_value("uom", null);
		}

		return frappe.db.get_value("Item", item_code, "stock_uom").then((result) => {
			if (frm.doc.item_code === item_code && result.message?.stock_uom) {
				return frm.set_value("uom", result.message.stock_uom);
			}
		});
	},
});
