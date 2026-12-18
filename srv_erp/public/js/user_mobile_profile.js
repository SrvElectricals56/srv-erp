(() => {
	const addMobileNumberLink = () => {
		if (frappe.session.user === "Guest") return;

		const userMenu = document.querySelector("#toolbar-user");
		if (!userMenu || userMenu.querySelector("#srv-update-mobile-number")) return;

		const link = document.createElement("button");
		link.type = "button";
		link.id = "srv-update-mobile-number";
		link.className = "btn-reset dropdown-item";
		link.textContent = "Update mobile number";
		link.addEventListener("click", openMobileNumberDialog);
		userMenu.prepend(link);
	};

	const openMobileNumberDialog = () => {
		frappe.call({ method: "srv_erp.login_otp.get_my_mobile_number" }).then((response) => {
			const dialog = new frappe.ui.Dialog({
				title: "Update mobile number",
				fields: [
					{
						fieldname: "mobile_no",
						label: "Mobile number",
						fieldtype: "Data",
						reqd: 1,
						default: response.message,
						description: "Use this number later to log in with OTP.",
					},
				],
				primary_action_label: "Save",
				primary_action(values) {
					dialog.disable_primary_action();
					frappe
						.call({
							method: "srv_erp.login_otp.update_my_mobile_number",
							args: { mobile_no: values.mobile_no },
						})
						.then(() => {
							frappe.show_alert({ message: "Mobile number updated", indicator: "green" });
							dialog.hide();
						})
						.finally(() => dialog.enable_primary_action());
				},
			});
			dialog.show();
		});
	};

	$(document).on("toolbar_setup", addMobileNumberLink);
	addMobileNumberLink();

	const observer = new MutationObserver(addMobileNumberLink);
	observer.observe(document.body, { childList: true, subtree: true });
	window.setTimeout(() => observer.disconnect(), 10000);
})();
