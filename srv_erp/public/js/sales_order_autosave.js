// Save through the standard form API so permissions, validation and approvals apply.
(() => {
	const REVIEW_FIELD = "custom_order_sent_for_review";
	const origin = frappe.__srv_so_autosave_origin ||= `${Date.now()}-${Math.random().toString(36).slice(2)}`;

	function filter_own_save_events() {
		const socket = frappe.realtime?.socket;
		if (!socket || socket.__srv_so_autosave_filter || !socket.listeners) return;
		// Preserve every native listener for outside edits. Only the echo of
		// this browser's own autosave is redundant with the save response.
		const listeners = socket.listeners("doc_update").slice();
		if (!listeners.length) return;
		for (const listener of listeners) {
			socket.off("doc_update", listener);
			socket.on("doc_update", function (data, ...args) {
				if (data.doctype === "Sales Order" && data.srv_autosave_origin === origin) return;
				return listener.call(this, data, ...args);
			});
		}
		socket.__srv_so_autosave_filter = true;
	}
	function adopt_saved_metadata(target, saved) {
		for (const key of ["creation", "owner", "modified", "modified_by", "docstatus"]) {
			if (saved[key] !== undefined) target[key] = saved[key];
		}
	}
	const blank_new_item = (row) => !row.item_code && Boolean(row.__islocal);
	function ready(frm, include_clean = false) {
		if (window.cur_frm !== frm || frm.doc.docstatus !== 0 || (!include_clean && !frm.is_dirty()) ||
			frm.save_disabled || frm.read_only || !frm.doc.items?.some((row) => row.item_code) ||
			frm.doc.items.some((row) => !row.item_code && (include_clean || !blank_new_item(row)))) return false;
		const permission = frm.is_new() ? "create" : "write";
		if (!frm.perm?.some((entry) => entry[permission])) return false;

		// Wait for incomplete rows/header fields without opening Missing Fields dialogs.
		return frappe.model.get_all_docs(frm.doc).filter(
			(doc) => include_clean || doc.doctype !== "Sales Order Item" || !blank_new_item(doc)
		).every((doc) => {
			const fields = frappe.meta.get_docfield_copy(doc.doctype, doc.name) || {};
			return Object.values(fields).every((df) => {
				let required = df.reqd;
				const expression = df.mandatory_depends_on;
				if (expression) {
					if (typeof expression === "function") required = expression(doc);
					else if (typeof expression === "string" && expression.startsWith("eval:")) {
						try {
							required = frappe.utils.eval(expression.slice(5), { doc, parent: frm.doc });
						} catch { return false; }
					} else required = typeof expression === "boolean" ? expression : doc[expression];
				}
				return !required || frappe.model.has_value(doc.doctype, doc.name, df.fieldname);
			});
		});
	}

	function sync_without_navigation(frm, result) {
		const saved = result.docs[0];
		const old_name = frm.docname || frm.doc.name;
		const original = frm.rename_notify;
		// Frappe's rename event normally routes to the saved document and
		// rebuilds the form. Keep its metadata cleanup without routing.
		if (original) {
			frm.rename_notify = function (...args) {
				const in_form = this.in_form;
				this.in_form = false;
				try { return original.apply(this, args); }
				finally { this.in_form = in_form; }
			};
		}
		try { frappe.model.sync(result); }
		finally { if (original) frm.rename_notify = original; }
		if (old_name !== saved.name && window.cur_frm === frm && frappe.router) {
			const route = ["Form", "Sales Order", saved.name];
			const url = frappe.router.make_url(["sales-order", saved.name]);
			window.history.replaceState(window.history.state, "", url);
			frappe.router.current_route = route;
			const previous = frappe.route_history?.at(-1);
			if (previous?.[0] === "Form" && previous[1] === "Sales Order" && previous[2] === old_name) {
				frappe.route_history[frappe.route_history.length - 1] = route;
			}
		}
	}

	function rebind_editors(frm) {
		// A background save renames new documents without rebuilding controls.
		// Repoint existing editors; refreshing them would discard unblurred input.
		for (const field of Object.values(frm.fields_dict || {})) {
			field.doc = frm.doc;
			field.docname = frm.doc.name;
			const grid = field.grid;
			if (!grid) continue;
			for (const grid_row of grid.grid_rows || []) {
				const old_name = grid_row.doc?.name;
				const row = (frm.doc[field.df.fieldname] || []).find(
					(d) => d.name === old_name || d.localname === old_name
				);
				if (!row) continue;
				grid_row.doc = row;
				grid_row.docname = row.name;
				if (grid.grid_rows_by_docname) {
					for (const [key, value] of Object.entries(grid.grid_rows_by_docname)) {
						if (value === grid_row && key !== row.name) delete grid.grid_rows_by_docname[key];
					}
					grid.grid_rows_by_docname[row.name] = grid_row;
				}
				grid_row.wrapper?.attr("data-name", row.name);
				grid_row.set_data?.();
				for (const control of [
					...Object.values(grid_row.on_grid_fields_dict || {}),
					...Object.values(grid_row.grid_form?.fields_dict || {}),
				]) {
					control.doc = row;
					control.docname = row.name;
				}
			}
		}
	}

	async function save(frm, send_for_review = false, show_errors = send_for_review) {
		if (!ready(frm, send_for_review)) return;
		frm.__srv_autosaving = true;
		let persisted = false;
		const attempt = JSON.stringify(frm.doc);
		try {
			await frm.script_manager.trigger("validate");
			await frm.script_manager.trigger("before_save");
			if (frappe.validated === false || !ready(frm, send_for_review)) return;
			const snapshot = JSON.stringify(frm.doc);
			const payload = JSON.parse(snapshot);
			if (!send_for_review) {
				payload.items = payload.items.filter((row) => !blank_new_item(row));
				payload.items.forEach((row, index) => { row.idx = index + 1; });
			}
			const omitted_blank_rows = payload.items.length !== frm.doc.items.length;
			const sent = JSON.stringify(payload);
			const response = await frappe.call({
				method: "srv_erp.selling.sales_order_autosave.save_draft",
				args: { doc: sent, send_for_review: send_for_review ? 1 : 0, origin },
				freeze: false, silent: !show_errors,
			});
			const result = response.message;
			if (!result?.docs?.length) throw new Error("Autosave returned no document");
			persisted = true;
			frm.__srv_autosave_error = null;
			const saved = result.docs[0];
			const edited = JSON.stringify(frm.doc) !== snapshot;
			const latest = edited || omitted_blank_rows ? JSON.parse(JSON.stringify(frm.doc)) : null;
			if (latest) {
				// Keep edits made during the request; carry forward server identities
				// and timestamp so the next save does not report a stale document.
				latest.name = saved.name;
				adopt_saved_metadata(latest, saved);
				if (saved.localname) latest.localname = saved.localname;
				delete latest.__islocal;
				for (const rows of Object.values(latest).filter(Array.isArray)) {
					for (const row of rows) {
						const server = (saved[row.parentfield] || []).find(
							(entry) => entry.localname === row.name || entry.name === row.name
						);
						if (server) {
							row.name = server.name;
							adopt_saved_metadata(row, server);
							if (server.localname) row.localname = server.localname;
							delete row.__islocal;
						}
						if (row.parenttype === "Sales Order") row.parent = saved.name;
					}
				}
				latest[REVIEW_FIELD] = 0; // New edits require an explicit Submit again.
				// An untouched blank placeholder is not an unsaved order change.
				// New typing still marks the order dirty through the normal handlers.
				latest.__unsaved = edited ? 1 : 0;
				// Sync only the merged snapshot. Applying the stale response first
				// can expose qty=1 to active controls and asynchronous item handlers.
				result.docs[0] = latest;
			}
			sync_without_navigation(frm, result);
			frm.docname = saved.name;
			frm.doc = frappe.get_doc("Sales Order", saved.name);
			rebind_editors(frm);
			delete frm.doc.localname;
			for (const rows of Object.values(frm.doc).filter(Array.isArray)) {
				for (const row of rows) delete row.localname;
			}
			await frm.script_manager.trigger("after_save");
			if (window.cur_frm === frm) frm.toolbar?.set_title?.();
			if (frm.is_dirty()) {
				// A blank editor stays local; do not repeatedly save unchanged items.
				if (edited) schedule(frm);
			} else if (window.cur_frm === frm) {
				// Update only the saved indicator and buttons. Refreshing the form
				// rebuilds item grids and interrupts typing, focus and open editors.
				frm.toolbar?.show_title_as_dirty?.();
				frm.toolbar?.set_primary_action?.();
				frm.states?.refresh?.();
				if (send_for_review) await frm.script_manager.trigger("srv_order_review_ready");
			}
		} catch (error) {
			let server_message;
			try {
				const messages = JSON.parse(error?.responseJSON?._server_messages || "[]");
				const last = messages.at(-1);
				server_message = typeof last === "string" ? JSON.parse(last).message : last?.message;
			} catch { /* Fall back to the request error below. */ }
			const detail = server_message || error?.message || error?.responseJSON?.exception ||
				(error?.status ? `HTTP ${error.status}` : __("Connection or server error"));
			console.error("Sales Order autosave:", detail);
			// Keep background saves quiet and the draft dirty. Submit runs the
			// validation again and displays its messages through the normal UI.
			frm.__srv_autosave_error = attempt;
			if (show_errors && !error?.responseJSON?._server_messages) {
				frappe.show_alert({
					message: persisted
						? __("Draft saved, but the save status could not update. Please reload the order.")
						: __("Autosave failed: {0}. Please save again.", [detail]),
					indicator: "red",
				});
			}
		} finally {
			frm.__srv_autosaving = false;
		}
	}

	function schedule(frm, delay = 1200) {
		clearTimeout(frm.__srv_autosave_timer);
		frm.__srv_autosave_timer = setTimeout(() => {
			if (frappe.request.ajax_count || frappe.ui.form.is_saving || frm.__srv_autosaving || frm.__srv_sending_for_review) {
				if (window.cur_frm === frm && frm.doc.docstatus === 0) schedule(frm);
				return;
			}
			frappe.validated = true;
			frm.__srv_autosave_promise = save(frm);
		}, delay);
	}

	async function send_for_review(frm) {
		if (frm.__srv_sending_for_review || frm.doc.docstatus !== 0) return;
		frm.__srv_sending_for_review = true;
		clearTimeout(frm.__srv_autosave_timer);
		try {
			// Finish any in-flight autosave before validating and saving the latest edits.
			await frm.__srv_autosave_promise;
			await frappe.after_ajax();
			if (!frappe.ui.form.check_mandatory(frm)) return;
			frappe.validated = true;
			await save(frm, true);
		} finally {
			frm.__srv_sending_for_review = false;
		}
	}

	async function submit_srv_order(frm) {
		if (frm.__srv_sending_for_review || frm.doc.docstatus !== 0) return;
		frm.__srv_sending_for_review = true;
		clearTimeout(frm.__srv_autosave_timer);
		try {
			await frm.__srv_autosave_promise;
			await frappe.after_ajax();
			if (!frappe.ui.form.check_mandatory(frm)) return;
			frappe.validated = true;
			if (frm.is_dirty()) await save(frm, false, true);
			await frappe.after_ajax();
			if (frm.is_dirty()) {
				frappe.show_alert({
					message: __("The latest order changes could not be saved. Fix the errors and submit again."),
					indicator: "red",
				});
				return;
			}
			frappe.dom.freeze();
			frm.selected_workflow_action = "Submit";
			try {
				await frm.script_manager.trigger("before_workflow_action");
				const doc = await frappe.xcall("frappe.model.workflow.apply_workflow", {
					doc: frm.doc,
					action: "Submit",
				});
				frappe.model.sync(doc);
				await frm.refresh();
				await frm.script_manager.trigger("after_workflow_action");
			} finally {
				frm.selected_workflow_action = null;
				frappe.dom.unfreeze();
			}
		} finally {
			frm.__srv_sending_for_review = false;
		}
	}

	async function submit_or_request_review(frm) {
		if (frm.doc.brand_filter === "SRV") {
			return submit_srv_order(frm);
		}
		return send_for_review(frm);
	}

	function setup(frm) {
		filter_own_save_events();
		if (frm.doc.docstatus === 0 && frm.is_new()) frm.doc[REVIEW_FIELD] = 0;
		// Grid editors normally commit only on blur. Commit typed values after
		// a short pause so quantities and other cells also autosave in place.
		$(frm.wrapper).off("input.srv_autosave").on(
			"input.srv_autosave", "input[data-fieldname], textarea[data-fieldname]", (event) => {
				const input = event.target;
				if (frm.doc.docstatus !== 0 || event.originalEvent?.isComposing || input.disabled || input.readOnly) return;
				// Link controls must resolve a selection through their native handler.
				if (["Link", "Dynamic Link"].includes(input.dataset.fieldtype)) return;
				clearTimeout(frm.__srv_input_timer);
				frm.__srv_input_timer = setTimeout(() => {
					if (window.cur_frm !== frm || frm.doc.docstatus !== 0 || !input.isConnected) return;
					$(input).trigger("change");
					schedule(frm);
				}, 600);
			}
		);
		$(frm.wrapper).off("dirty.srv_autosave").on("dirty.srv_autosave", () => {
			// Autosave is not submission. Editing a handed-off draft returns it
			// to preparation so Actions cannot bypass a fresh explicit Submit.
			if (frm.doc.docstatus === 0) frm.doc[REVIEW_FIELD] = 0;
			schedule(frm);
			if (frm.doc.docstatus === 0 && frm.doc.workflow_state === "Pending" && Number(frm.doc[REVIEW_FIELD]) !== 1) {
				frm.states?.setup_btn(false);
			}
		});
		if (frm.states && !frm.states.__srv_autosave_setup) {
			const original = frm.states.setup_btn;
			frm.states.setup_btn = function (...args) {
				original.apply(this, args);
				frm.page.actions_btn_group.find(".actions-btn-group-label").text(__("Actions"));
				if (frm.doc.docstatus !== 0 || frm.doc.workflow_state !== "Pending") return;
				if (Number(frm.doc[REVIEW_FIELD]) === 1) return;
				frm.page.hide_actions_menu();
				const permission = frm.is_new() ? "create" : "write";
				if (frm.save_disabled || frm.read_only || !frm.perm?.some((p) => p[permission])) return;
				const submitter_role = frappe.boot.srv_erp_sales_order_item_approval?.submitter_role;
				const can_submit = frappe.session.user === "Administrator" ||
					Boolean(submitter_role && frappe.user.has_role(submitter_role));
				if (!can_submit) return;
				frm.page.set_primary_action(__("Submit"), () => submit_or_request_review(frm));
				frm.toolbar.current_status = "Submit";
			};
			frm.states.__srv_autosave_setup = true;
		}
		if (frm.doc.docstatus === 0 && frm.doc.workflow_state === "Pending" && Number(frm.doc[REVIEW_FIELD]) !== 1) {
			frm.states?.setup_btn(false);
		}
	}
	frappe.ui.form.on("Sales Order", { onload: setup, refresh: setup });
	frappe.ui.form.on("Sales Order Item", {
		items_add(frm) {
			if (frm.doc.docstatus !== 0) return;
			frm.doc[REVIEW_FIELD] = 0;
			// Save completed rows now; keep the newly added blank editor local.
			schedule(frm, 0);
		},
	});
})();
