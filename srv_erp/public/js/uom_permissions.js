frappe.provide("srv_erp.uom_permissions");


srv_erp.uom_permissions.is_administrator = function () {
	return frappe.session.user === "Administrator" || frappe.user.has_role("System Manager");
};


frappe.ui.form.on("UOM", {
	refresh(frm) {
		if (!srv_erp.uom_permissions.is_administrator()) {
			frm.set_read_only();
		}
	},
});


frappe.listview_settings.UOM = {
	onload(listview) {
		if (srv_erp.uom_permissions.is_administrator()) return;

		listview.can_create = false;
		listview.can_write = false;
		listview.page.clear_primary_action();
		listview.page.clear_actions_menu();
	},
};
