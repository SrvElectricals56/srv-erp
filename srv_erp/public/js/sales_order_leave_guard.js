// Save only on an explicit choice; never save or delete during beforeunload.
(() => {
	if (frappe.__srv_order_leave_guard) return;
	const state = frappe.__srv_order_leave_guard = { frm: null, url: null, busy: false };
	const needs_choice = () => state.frm && window.cur_frm === state.frm &&
		state.frm.doc.docstatus === 0 && (state.frm.is_new() || state.frm.is_dirty());

	function choose() {
		if (state.choice) return state.choice;
		state.choice = new Promise((resolve) => {
			const frm = state.frm;
			let finished = false;
			const dialog = new frappe.ui.Dialog({
				title: __("Save or Delete Sales Order"),
				fields: [{ fieldtype: "HTML", options: __(
					"Save this order before leaving, or delete it? Deleting a saved draft removes the entire order."
				) }],
				primary_action_label: __("Save Order"),
				primary_action: () => finish(false),
				secondary_action_label: __("Delete Order"),
				secondary_action: () => finish(true),
				onhide: () => { if (!finished && !state.busy) resolve(false); },
			});
			dialog.$wrapper?.on("hide.bs.modal.srv_order_leave", (event) => {
				if (state.busy && !finished) event.preventDefault();
			});
			async function finish(remove) {
				if (state.busy) return;
				state.busy = true;
				dialog.get_primary_btn().prop("disabled", true);
				dialog.get_secondary_btn().prop("disabled", true);
				try {
					// Commit the active cell before running the normal form save.
					document.activeElement?.blur();
					await frappe.after_ajax();
					if (remove) {
						if (!frm.is_new()) {
							if (!frappe.model.can_delete("Sales Order")) {
								frappe.throw(__("You do not have permission to delete this Sales Order. Save the order to leave."));
							}
							await frappe.call({ method: "frappe.client.delete",
								args: { doctype: "Sales Order", name: frm.doc.name }, freeze: true });
						}
						frm.doc.__unsaved = 0;
						frappe.model.delete_from_locals("Sales Order", frm.doc.name);
					} else {
						await frm.save();
						if (frm.is_new() || frm.is_dirty()) return;
					}
					window.removeEventListener("beforeunload", frm.beforeUnloadListener, { capture: true });
					finished = true;
					dialog.hide();
					resolve(true);
				} catch (error) {
					// Frappe displays permission, validation and request failures.
					console.error("Sales Order leave action failed", error);
				} finally {
					state.busy = false;
					dialog.get_primary_btn().prop("disabled", false);
					dialog.get_secondary_btn().prop("disabled", false);
				}
			}
			dialog.show();
		}).finally(() => { state.choice = null; });
		return state.choice;
	}

	const route = frappe.router.route;
	frappe.router.route = async function (...args) {
		if (state.busy && needs_choice() && window.location.href !== state.url) {
			// Saving a new order can rename its route. Other clicks must wait.
			const target = await this.parse();
			if (target[0] !== "Form" || target[1] !== "Sales Order" ||
				target[2] !== state.frm.doc.name || state.frm.is_new()) {
				window.history.replaceState(window.history.state, "", state.url);
				return;
			}
		}
		if (!state.busy && needs_choice() && window.location.href !== state.url) {
			const destination = window.location.href;
			window.history.replaceState(window.history.state, "", state.url);
			if (!await choose()) return;
			state.frm = null;
			window.history.replaceState(window.history.state, "", destination);
		}
		return route.apply(this, args);
	};

	window.addEventListener("beforeunload", (event) => {
		if (needs_choice()) {
			event.preventDefault();
			event.returnValue = "";
		}
	});
	document.addEventListener("click", async (event) => {
		const link = event.target.closest?.("a[href]");
		if (!link || link.target === "_blank" || event.ctrlKey || event.metaKey || event.shiftKey ||
			event.button !== 0 || !needs_choice()) return;
		const target = new URL(link.href, window.location.href);
		if (!/^https?:$/.test(target.protocol) ||
			(target.origin === window.location.origin &&
				(frappe.router.is_app_route(target.pathname) ||
				(target.pathname === window.location.pathname && target.search === window.location.search)))) return;
		event.preventDefault();
		event.stopImmediatePropagation();
		if (await choose()) {
			state.frm = null;
			window.location.assign(target.href);
		}
	}, true);
	window.addEventListener("keydown", async (event) => {
		if (!(event.key === "F5" || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "r"))) return;
		if (!needs_choice()) return;
		event.preventDefault();
		event.stopImmediatePropagation();
		if (await choose()) {
			state.frm = null;
			window.location.reload();
		}
	}, true);

	frappe.ui.form.on("Sales Order", {
		refresh(frm) {
			state.frm = frm;
			state.url = window.location.href;
			if (frm.__srv_reload_guard) return;
			const reload = frm.reload_doc;
			frm.reload_doc = async function (...args) {
				if (!state.busy && needs_choice()) {
					if (!await choose()) return;
					if (!locals[frm.doctype]?.[frm.doc.name]) return frappe.set_route("List", "Sales Order");
				}
				return reload.apply(this, args);
			};
			frm.__srv_reload_guard = true;
		},
	});
})();
