frappe.listview_settings["Safety Stock Alert"] = {
	hide_name_column: true,
	add_fields: ["notification_type", "status", "company", "item_code", "item_name", "shortage_qty"],
	get_indicator(doc) {
		if (doc.status === "Resolved") {
			return [__("Resolved"), "green", "status,=,Resolved"];
		}
		const color = doc.notification_type === "Stock Empty Alarm" ? "red" : "orange";
		return [__("Open"), color, "status,=,Open"];
	},
	button: {
		show(doc) {
			return doc.status === "Open";
		},
		get_label() {
			return __("Stock Entry");
		},
		get_description(doc) {
			return __("Open Stock Entry for {0}", [doc.item_name || doc.item_code]);
		},
		action(doc) {
			const defaults = { stock_entry_type: "Godown In" };
			if (doc.company) {
				defaults.company = doc.company;
			}
			frappe.new_doc("Stock Entry", defaults, (se) => {
				const row = frappe.model.add_child(se, "Stock Entry Detail", "items");
				row.item_code = doc.item_code;
				row.qty = doc.shortage_qty > 0 ? doc.shortage_qty : 1;
			});
		},
	},
};
