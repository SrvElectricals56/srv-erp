// Frappe caches Page scripts in localStorage across reloads.
// Discard the earlier receivables page so Desk fetches the manual register.
(() => {
	try {
		const key = "_page:overdues";
		const cached = localStorage.getItem(key);
		if (cached && !cached.includes("OVERDUES_MANUAL_REGISTER_V23")) {
			localStorage.removeItem(key);
		}
	} catch (_) {
		// Desk can load the page directly when browser storage is unavailable.
	}
})();

$(document).on("app_ready", function () {
	if (!frappe.boot.overdues_access) return;
	frappe.search.utils.make_function_searchable(function () {
		frappe.set_route("overdues");
	}, "Overdues");
});
