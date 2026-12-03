(() => {
	const api = "srv_erp.user_email_verification.";
	const states = new WeakMap();
	const email_of = (frm) => (frm.doc.email || "").trim().toLowerCase();

	function render_roles(frm, state) {
		const field = frm.fields_dict.custom_new_user_roles;
		if (!field || !frm.can_edit_roles) return;
		field.$wrapper.toggle(Boolean(state.verified));
		if (!state.verified || frm._new_user_roles_editor) return;
		$("<label class='control-label'></label>").text(__("Assign Roles")).appendTo(field.$wrapper);
		const area = $("<div class='role-editor'></div>").appendTo(field.$wrapper);
		frm._new_user_roles_editor = new frappe.RoleEditor(area, frm, false);
	}

	function render(frm) {
		if (!frm.is_new()) return;
		const field = frm.fields_dict.custom_email_verification;
		if (!field) return;
		let state = states.get(frm);
		if (!state || state.doc !== frm.doc || state.email !== email_of(frm)) {
			if (!state || state.doc !== frm.doc) {
				frm.fields_dict.custom_new_user_roles?.$wrapper.empty();
				delete frm._new_user_roles_editor;
			}
			state = { doc: frm.doc, email: email_of(frm), code: "", verified: false, available: false };
			states.set(frm, state);
			delete frm.doc.email_verification_otp;
		}
		render_roles(frm, state);
		field.$wrapper.empty();
		const box = $('<div class="form-group"></div>').appendTo(field.$wrapper);
		const label = $('<label class="control-label"></label>').text(__("Email OTP")).appendTo(box);
		const input = $('<input type="text" class="form-control" inputmode="numeric" autocomplete="one-time-code" maxlength="6">')
			.attr("placeholder", __("Enter the six-digit code"))
			.val(state.code).appendTo(box);
		const actions = $('<div class="mt-2"></div>').appendTo(box);
		const status = $('<div class="small text-muted mt-2"></div>').appendTo(box);
		status.text(state.verified ? __("Verified. Select roles, then save.") : __("Send an OTP to verify this email before saving."));
		function show_verification() {
			label.toggle(!state.verified);
			input.toggle(!state.verified);
			send_button.toggle(!state.verified);
			status.toggle(!state.verified);
			verify_button.text(state.verified ? __("Verified") : __("Verify OTP"))
				.toggleClass("btn-success", state.verified)
				.toggleClass("btn-primary", !state.verified)
				.prop("disabled", state.verified || !state.available);
			status.toggleClass("text-success", state.verified)
				.toggleClass("text-muted", !state.verified);
		}
		input.on("input", () => {
			state.code = input.val().trim();
			state.verified = false;
			show_verification();
			render_roles(frm, state);
			delete frm.doc.email_verification_otp;
			status.text(__("Click Verify OTP to verify this code."));
		});
		const send_button = $('<button type="button" class="btn btn-default btn-sm mr-2"></button>')
			.text(__("Send / Resend OTP")).appendTo(actions).on("click", async function () {
				if (!state.available) return;
				$(this).prop("disabled", true);
				try {
					await frappe.call({ method: api + "send_otp", args: { email: state.email }, freeze: true });
					if (email_of(frm) !== state.email) return;
					state.verified = false;
					show_verification();
					render_roles(frm, state);
					state.code = "";
					input.val("");
					delete frm.doc.email_verification_otp;
					status.text(__("OTP sent. Check this email's inbox. The code expires in 10 minutes."));
				} finally { $(this).prop("disabled", !state.available); }
			});
		const verify_button = $('<button type="button" class="btn btn-primary btn-sm"></button>')
			.text(__("Verify OTP")).appendTo(actions).on("click", async function () {
				if (!state.available) return;
				const code = input.val().trim();
				if (!/^\d{6}$/.test(code)) frappe.throw(__("Enter a six-digit OTP."));
				$(this).prop("disabled", true);
				try {
					const result = await frappe.call({ method: api + "verify_otp", args: { email: state.email, code }, freeze: true });
					if (!result.message) return;
					if (email_of(frm) !== state.email || input.val().trim() !== code) return;
					state.verified = true;
					render_roles(frm, state);
					frm.doc.email_verification_otp = code;
					status.text(__("Verified. Select roles, then save."));
				} finally { show_verification(); }
			});
		show_verification();
		send_button.prop("disabled", true);
		input.prop("disabled", true);
		if (!state.email || !/^[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+$/.test(state.email)) {
			status.text(__("Enter a complete email address to continue."));
			return;
		}
		status.text(__("Checking email availability..."));
		frappe.call({
			method: api + "check_email_availability",
			args: { email: state.email },
		}).then((result) => {
			if (states.get(frm) !== state || email_of(frm) !== state.email || !$.contains(document, box[0])) return;
			state.available = Boolean(result.message?.available);
			send_button.prop("disabled", !state.available);
			input.prop("disabled", !state.available);
			show_verification();
			status.toggleClass("text-danger", !state.available).text(state.available
				? (state.verified ? __("Verified. Select roles, then save.") : __("Send an OTP to verify this email before saving."))
				: (result.message?.invalid
					? __("Enter a complete, valid email address to continue.")
					: __("This email already exists. Please enter a different email address.")));
			if (!state.available) {
				state.verified = false;
				state.code = "";
				input.val("");
				delete frm.doc.email_verification_otp;
				render_roles(frm, state);
				show_verification();
				frm.fields_dict.email.$input?.trigger("focus");
			}
		}).catch(() => {
			if (states.get(frm) === state && email_of(frm) === state.email && $.contains(document, box[0])) {
				state.available = false;
				state.verified = false;
				delete frm.doc.email_verification_otp;
				send_button.prop("disabled", true);
				input.prop("disabled", true);
				render_roles(frm, state);
				show_verification();
				status.text(__("Unable to check this email. Enter a valid email address and try again."));
			}
		});
	}

	frappe.ui.form.on("User", {
		refresh: render,
		email: render,
		validate(frm) {
			if (frm.is_new()) frm._new_user_roles_editor?.set_roles_in_table();
		},
		before_save(frm) {
			if (frm.is_new() && (!states.get(frm)?.verified || states.get(frm).email !== email_of(frm))) {
				frappe.validated = false;
				frappe.throw(__("Verify the OTP below Email before saving this User."));
			}
		},
	});

	const Base = frappe.ui.form.UserQuickEntryForm || frappe.ui.form.QuickEntryForm;
	frappe.ui.form.UserQuickEntryForm = class extends Base {
		set_meta_and_mandatory_fields() {
			super.set_meta_and_mandatory_fields();
			const index = this.mandatory.findIndex((df) => df.fieldname === "email");
			this.mandatory.splice(index + 1, 0, {
				fieldname: "custom_email_verification", fieldtype: "HTML",
			});
			if (!this.mandatory.some((df) => df.fieldname === "new_password")) {
				this.mandatory.push({
					fieldname: "new_password",
					fieldtype: "Password",
					label: __("Password"),
					description: __("Optional. Set a password for the new user."),
				});
			}
			this.skip_redirect_on_error = true;
		}
		render_dialog() {
			super.render_dialog();
			this.otp_form = {
				doc: this.dialog.doc,
				fields_dict: this.dialog.fields_dict,
				is_new: () => true,
			};
			const email = this.dialog.fields_dict.email;
			const original = email.df.onchange;
			email.df.onchange = () => {
				if (original) original.call(email);
				this.dialog.doc.email = email.get_value();
				render(this.otp_form);
			};
			render(this.otp_form);
		}
		async insert(values) {
			try {
				this.update_doc(values);
				const state = states.get(this.otp_form);
				if (!state?.verified || state.email !== email_of(this.otp_form)) {
					frappe.throw(__("Verify the OTP below Email before saving this User."));
				}
				return await super.insert(values);
			} finally {
				this.dialog.working = false;
				this.dialog.clear_message();
			}
		}
	};
})();
