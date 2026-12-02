frappe.ui.form.on("Item Expense", {
	setup(frm) {
		frm.set_query("item_code", () => ({
			filters: {
				variant_of: ["in", ["", null]],
			},
		}));
	},
});
