$(document).on("app_ready", function () {
	if (frappe.boot.smart_dsr_access) {
		frappe.search.utils.make_function_searchable(function () {
			frappe.set_route("smart-dsr");
		}, "Smart DSR");
	}
	if (frappe.boot.smart_dsr_admin_access) {
		frappe.search.utils.make_function_searchable(function () {
			window.location.assign("/app/smart-dsr/admin");
		}, "Smart DSR Admin");
	}
});
