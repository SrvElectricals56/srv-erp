// Save only on an explicit choice; never save or delete during beforeunload.
(() => {
	if (frappe.__srv_order_leave_guard) {
		return;
	}
	const state = { frm: null, url: null, busy: false, choice: null };
	frappe.__srv_order_leave_guard = state;

	function has_unsaved_order() {
		const frm = state.frm;
		return (
			frm &&
			window.cur_frm === frm &&
			frm.doc.docstatus === 0 &&
			(frm.is_new() || frm.is_dirty())
		);
	}

	function set_dialog_busy(dialog, busy) {
		state.busy = busy;
		dialog.get_primary_btn().prop("disabled", busy);
		dialog.get_secondary_btn().prop("disabled", busy);
	}

	// Discarding a saved draft deletes the document; a new order exists only locally.
	async function discard_order(frm) {
		if (!frm.is_new()) {
			if (!frappe.model.can_delete("Sales Order")) {
				frappe.throw(
					__(
						"You do not have permission to discard this Sales Order. Save the order to leave."
					)
				);
			}
			await frappe.call({
				method: "frappe.client.delete",
				args: { doctype: "Sales Order", name: frm.doc.name },
				freeze: true,
			});
		}
		frm.doc.__unsaved = 0;
		frappe.model.delete_from_locals("Sales Order", frm.doc.name);
	}

	async function save_order(frm) {
		await frm.save();
		return !frm.is_new() && !frm.is_dirty();
	}

	// Share one dialog across navigation attempts. Closing it keeps the order open.
	function confirm_leave() {
		if (state.choice) {
			return state.choice;
		}
		state.choice = new Promise((resolve) => {
			const frm = state.frm;
			let finished = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Save or Discard Sales Order"),
				fields: [
					{
						fieldtype: "HTML",
						options: __(
							"Save this order before leaving, or discard it? Discarding a saved draft removes the entire order."
						),
					},
				],
				primary_action_label: __("Save Order"),
				primary_action: () => complete_action("save"),
				secondary_action_label: __("Discard Order"),
				secondary_action: () => complete_action("discard"),
				onhide: () => {
					if (!finished && !state.busy) {
						resolve(false);
					}
				},
			});
			dialog.$wrapper?.on("hide.bs.modal.srv_order_leave", (event) => {
				if (state.busy && !finished) {
					event.preventDefault();
				}
			});
			async function complete_action(action) {
				if (state.busy) {
					return;
				}
				set_dialog_busy(dialog, true);
				try {
					// Commit the active cell before running the normal form save.
					document.activeElement?.blur();
					await frappe.after_ajax();
					if (action === "discard") {
						await discard_order(frm);
					} else if (!(await save_order(frm))) {
						return;
					}
					window.removeEventListener("beforeunload", frm.beforeUnloadListener, {
						capture: true,
					});
					finished = true;
					dialog.hide();
					resolve(true);
				} catch (error) {
					// Frappe displays permission, validation and request failures.
					console.error("Sales Order leave action failed", error);
				} finally {
					set_dialog_busy(dialog, false);
				}
			}
			dialog.show();
		}).finally(() => {
			state.choice = null;
		});
		return state.choice;
	}

	function restore_url(url) {
		window.history.replaceState(window.history.state, "", url);
	}

	function is_saved_order_route(target) {
		return (
			target[0] === "Form" &&
			target[1] === "Sales Order" &&
			target[2] === state.frm.doc.name &&
			!state.frm.is_new()
		);
	}

	const original_route = frappe.router.route;
	frappe.router.route = async function (...args) {
		if (state.busy && has_unsaved_order() && window.location.href !== state.url) {
			// Saving a new order can rename its route. Other clicks must wait.
			const target = await this.parse();
			if (!is_saved_order_route(target)) {
				restore_url(state.url);
				return;
			}
		}
		if (!state.busy && has_unsaved_order() && window.location.href !== state.url) {
			const destination = window.location.href;
			restore_url(state.url);
			if (!(await confirm_leave())) {
				return;
			}
			state.frm = null;
			restore_url(destination);
		}
		return original_route.apply(this, args);
	};

	function handle_before_unload(event) {
		if (has_unsaved_order()) {
			event.preventDefault();
			event.returnValue = "";
		}
	}

	function is_internal_destination(target) {
		if (target.origin !== window.location.origin) {
			return false;
		}
		const same_page =
			target.pathname === window.location.pathname &&
			target.search === window.location.search;
		return frappe.router.is_app_route(target.pathname) || same_page;
	}

	async function handle_link_click(event) {
		const link = event.target.closest?.("a[href]");
		const modified_click = event.ctrlKey || event.metaKey || event.shiftKey;
		if (!link || link.target === "_blank" || modified_click || event.button !== 0) {
			return;
		}
		if (!has_unsaved_order()) {
			return;
		}
		const target = new URL(link.href, window.location.href);
		if (!/^https?:$/.test(target.protocol) || is_internal_destination(target)) {
			return;
		}
		event.preventDefault();
		event.stopImmediatePropagation();
		if (await confirm_leave()) {
			state.frm = null;
			window.location.assign(target.href);
		}
	}

	async function handle_refresh_shortcut(event) {
		const refresh_shortcut =
			event.key === "F5" ||
			((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "r");
		if (!refresh_shortcut || !has_unsaved_order()) {
			return;
		}
		event.preventDefault();
		event.stopImmediatePropagation();
		if (await confirm_leave()) {
			state.frm = null;
			window.location.reload();
		}
	}

	window.addEventListener("beforeunload", handle_before_unload);
	document.addEventListener("click", handle_link_click, true);
	window.addEventListener("keydown", handle_refresh_shortcut, true);

	function setup_reload_guard(frm) {
		if (frm.__srv_reload_guard) {
			return;
		}
		const original_reload = frm.reload_doc;
		frm.reload_doc = async function (...args) {
			if (!state.busy && has_unsaved_order()) {
				if (!(await confirm_leave())) {
					return;
				}
				if (!locals[frm.doctype]?.[frm.doc.name]) {
					return frappe.set_route("List", "Sales Order");
				}
			}
			return original_reload.apply(this, args);
		};
		frm.__srv_reload_guard = true;
	}

	frappe.ui.form.on("Sales Order", {
		refresh(frm) {
			state.frm = frm;
			state.url = window.location.href;
			setup_reload_guard(frm);
		},
	});
})();
