/* global erpnext */

const sales_order_brand_field = "brand_filter";
const sales_order_attribute_fields = ["branding_type", "color", "marketed_by"];
const sales_order_rate_discount_field = "srv_discount_percentage";
const sales_order_base_rate_field = "srv_rate_before_discount";
const sales_order_last_discount_field = "srv_last_discount_percentage";
const sales_order_discount_table_field = "srv_discounts";
const sales_order_discount_percentage_field = "discount_percentage";
const sales_order_discount_total_field = "srv_total_discount_percentage";
const sales_order_discount_breakdown_field = "srv_discount_breakdown";
const legacy_order_discount_field = "custom_discount__as_per_list";
const hidden_standard_total_fields = [
	"base_grand_total",
	"base_rounding_adjustment",
	"base_rounded_total",
	"base_in_words",
	"grand_total",
	"rounding_adjustment",
	"rounded_total",
	"in_words",
	"advance_paid",
	"disable_rounded_total",
];
const sales_order_pending_qty_field = "srv_pending_qty";
const sales_order_current_stock_field = "srv_current_stock";
const hide_fully_delivered_label = "Hide Fully Delivered Items";
const show_fully_delivered_label = "Show Fully Delivered Items";
const sales_order_discount_refresh_fields = [
	"rate",
	"amount",
	"net_rate",
	"net_amount",
	"base_rate",
	"base_amount",
];

function set_sales_order_uom_editability(frm, cdt, cdn, editable) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;

	if (!grid) {
		return;
	}

	const grid_row = grid.get_row(cdn);

	if (!grid_row) {
		return;
	}

	if (typeof grid_row.toggle_editable === "function") {
		grid_row.toggle_editable("uom", editable);
	}
}

async function get_sales_order_uom(item_group) {
	if (!item_group) {
		return null;
	}

	const hierarchy = [];
	let current_group = item_group;

	while (current_group) {
		hierarchy.push(current_group);

		const response = await frappe.db.get_value(
			"Item Group",
			current_group,
			"parent_item_group"
		);

		current_group = response.message?.parent_item_group || null;
	}

	for (let i = hierarchy.length - 1; i >= 0; i--) {
		const group_name = hierarchy[i];

		const response = await frappe.db.get_value(
			"Item Group",
			group_name,
			"custom_sales_order_uom"
		);

		const sales_order_uom = response.message?.custom_sales_order_uom;

		if (sales_order_uom) {
			return sales_order_uom;
		}
	}

	return null;
}

async function get_item_sales_order_uom(item_code) {
	if (!item_code) {
		return null;
	}

	const response = await frappe.db.get_value("Item", item_code, "item_group");

	const item_group = response.message?.item_group;

	if (!item_group) {
		return null;
	}

	return await get_sales_order_uom(item_group);
}

async function apply_sales_order_uom(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	if (!row || !row.item_code) {
		return;
	}

	const allowed_uom = await get_item_sales_order_uom(row.item_code);

	if (!allowed_uom) {
		row.__srv_sales_order_uom = null;
		set_sales_order_uom_editability(frm, cdt, cdn, true);
		return;
	}

	row.__srv_sales_order_uom = allowed_uom;

	if (row.uom !== allowed_uom) {
		await frappe.model.set_value(cdt, cdn, "uom", allowed_uom);
	}

	set_sales_order_uom_editability(frm, cdt, cdn, false);
	refresh_field("uom", cdn, "items");
}

function copy_parent_value_to_items(frm, fieldname) {
	if (!frm.doc[fieldname]) {
		return;
	}

	(frm.doc.items || []).forEach((row) => {
		frappe.model.set_value(row.doctype, row.name, fieldname, frm.doc[fieldname]);
	});
}

function set_item_attribute_defaults(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	sales_order_attribute_fields.forEach((fieldname) => {
		if (frm.doc[fieldname]) {
			frappe.model.set_value(cdt, cdn, fieldname, frm.doc[fieldname]);
		} else {
			frm.script_manager.copy_from_first_row("items", row, [fieldname]);
		}
	});
}

function copy_item_value_to_all_rows(frm, cdt, cdn, fieldname) {
	if (!frm.doc[fieldname]) {
		erpnext.utils.copy_value_in_all_rows(frm.doc, cdt, cdn, "items", fieldname);
	}
}

function validate_discount_percentage(cdt, cdn) {
	const row = locals[cdt][cdn];
	const discount_percentage = flt(row[sales_order_rate_discount_field]);

	if (discount_percentage < 0 || discount_percentage > 100) {
		frappe.model.set_value(cdt, cdn, sales_order_rate_discount_field, 0);
		frappe.throw(__("Discount (%) on Rate must be between 0 and 100."));
	}
}

function get_previous_discounted_rate(row) {
	const base_rate = flt(row[sales_order_base_rate_field]);
	const discount_percentage = flt(row[sales_order_last_discount_field]);

	if (!base_rate || !discount_percentage) {
		return null;
	}

	return flt(base_rate * (1 - discount_percentage / 100), precision("rate", row));
}

function is_previous_discounted_rate(row) {
	const previous_discounted_rate = get_previous_discounted_rate(row);

	if (previous_discounted_rate === null) {
		return false;
	}

	return Math.abs(flt(row.rate) - previous_discounted_rate) <= 0.000001;
}

function calculate_discounted_rate(row, base_rate) {
	return flt(
		base_rate * (1 - flt(row[sales_order_rate_discount_field]) / 100),
		precision("rate", row)
	);
}

function apply_rate_discount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const discount_percentage = flt(row[sales_order_rate_discount_field]);
	let base_rate = flt(row[sales_order_base_rate_field]);

	if (row.__applying_srv_rate_discount) {
		return;
	}

	if (discount_percentage) {
		if (!base_rate || (flt(row.rate) && !is_previous_discounted_rate(row))) {
			base_rate = flt(row.rate);
		}

		// Item details load asynchronously. Do not turn an unloaded rate into
		// a zero selling rate (ERPNext interprets that as a 100% discount).
		if (!base_rate && !flt(row.rate) && !flt(row[sales_order_last_discount_field])) {
			return;
		}

		row.__applying_srv_rate_discount = true;

		frappe.model
			.set_value(cdt, cdn, {
				[sales_order_base_rate_field]: base_rate,
				rate: calculate_discounted_rate(row, base_rate),
				[sales_order_last_discount_field]: discount_percentage,
			})
			.then(() => {
				row.__applying_srv_rate_discount = false;
				refresh_discount_calculated_fields(frm, cdt, cdn);
			});

		return;
	}

	if (base_rate && is_previous_discounted_rate(row)) {
		row.__applying_srv_rate_discount = true;

		frappe.model
			.set_value(cdt, cdn, {
				rate: base_rate,
				[sales_order_base_rate_field]: 0,
				[sales_order_last_discount_field]: 0,
			})
			.then(() => {
				row.__applying_srv_rate_discount = false;
				refresh_discount_calculated_fields(frm, cdt, cdn);
			});

		return;
	}

	frappe.model.set_value(cdt, cdn, {
		[sales_order_base_rate_field]: 0,
		[sales_order_last_discount_field]: 0,
	});

	refresh_discount_calculated_fields(frm, cdt, cdn);
}

function schedule_rate_discount(frm, cdt, cdn) {
	setTimeout(() => apply_rate_discount(frm, cdt, cdn), 0);
}

function refresh_discount_calculated_fields(frm, cdt, cdn) {
	setTimeout(() => {
		if (frm.cscript && frm.cscript.calculate_taxes_and_totals) {
			frm.cscript.calculate_taxes_and_totals();
		}

		sales_order_discount_refresh_fields.forEach((fieldname) => {
			refresh_field(fieldname, cdn, "items");
		});

		frm.refresh_fields([
			"total",
			"net_total",
			"base_total",
			"base_net_total",
			"grand_total",
			"rounded_total",
		]);
		render_order_discount_breakdown(frm);
	}, 0);
}

function get_pending_qty(row) {
	return Math.max(flt(row.qty) - flt(row.delivered_qty), 0);
}

function is_fully_delivered(row) {
	return flt(row.qty) > 0 && get_pending_qty(row) <= 0;
}

function update_pending_qty(row) {
	row[sales_order_pending_qty_field] = get_pending_qty(row);
}

function setup_delivery_item_filter(frm) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;

	if (!grid || grid.__srv_unfiltered_get_data) {
		return;
	}

	grid.__srv_unfiltered_get_data = grid.get_data.bind(grid);
	grid.get_data = function (filter_field) {
		const data = grid.__srv_unfiltered_get_data(filter_field) || [];

		if (!frm.__srv_hide_fully_delivered_items) {
			return data;
		}

		return data.filter((row) => !is_fully_delivered(row));
	};
}

function refresh_sales_order_items_grid(frm) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;

	if (!grid) {
		return;
	}

	(frm.doc.items || []).forEach(update_pending_qty);

	if (grid.grid_pagination) {
		grid.grid_pagination.page_index = 1;
	}

	grid.refresh();
}

function add_delivery_item_filter_button(frm) {
	[hide_fully_delivered_label, show_fully_delivered_label].forEach((label) => {
		frm.remove_custom_button(__(label), __("View"));
	});

	if (frm.doc.docstatus !== 1) {
		return;
	}

	const label = frm.__srv_hide_fully_delivered_items
		? show_fully_delivered_label
		: hide_fully_delivered_label;

	frm.add_custom_button(
		__(label),
		() => {
			frm.__srv_hide_fully_delivered_items = !frm.__srv_hide_fully_delivered_items;

			refresh_sales_order_items_grid(frm);
			add_delivery_item_filter_button(frm);
		},
		__("View")
	);
}

function refresh_pending_qty(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	update_pending_qty(row);
	refresh_field(sales_order_pending_qty_field, cdn, "items");

	if (frm.__srv_hide_fully_delivered_items) {
		refresh_sales_order_items_grid(frm);
	}
}

function current_stock_is_enabled() {
	const field = frappe.meta.get_docfield("Sales Order Item", sales_order_current_stock_field);

	return Boolean(field && !cint(field.hidden) && cint(field.in_list_view));
}

function refresh_current_stock(frm) {
	if (!current_stock_is_enabled()) {
		return;
	}

	const rows = (frm.doc.items || [])
		.filter((row) => row.name && row.item_code && row.warehouse)
		.map((row) => ({
			name: row.name,
			item_code: row.item_code,
			warehouse: row.warehouse,
		}));

	if (!rows.length) {
		return;
	}

	const request_id = (frm.__srv_current_stock_request_id || 0) + 1;

	frm.__srv_current_stock_request_id = request_id;

	frappe.call({
		method: "srv_erp.selling.sales_order_ui.get_sales_order_item_stock",
		args: { rows },

		callback: (response) => {
			if (request_id !== frm.__srv_current_stock_request_id) {
				return;
			}

			const stock_by_row = response.message || {};

			(frm.doc.items || []).forEach((row) => {
				row[sales_order_current_stock_field] = flt(stock_by_row[row.name]);

				refresh_field(sales_order_current_stock_field, row.name, "items");
			});
		},
	});
}

function schedule_current_stock_refresh(frm) {
	clearTimeout(frm.__srv_current_stock_timer);

	frm.__srv_current_stock_timer = setTimeout(() => refresh_current_stock(frm), 250);
}

const sales_order_inline_item_fields = [
	"item_code", "qty", "rate", "uom", "conversion_factor", "delivery_date",
];

async function with_sales_order_loading(action) {
	frappe.dom.freeze(__("Loading…"));
	try {
		return await action();
	} finally {
		frappe.dom.unfreeze();
	}
}

function setup_sales_order_loading(frm) {
	if (frm.__srv_loading_installed) return;
	frm.__srv_loading_installed = true;
	// Native Save owns its request overlay. Its promise can remain pending
	// when validation stops the save, so do not freeze around that promise.
	for (const method of ["reload_doc"]) {
		const original = frm[method];
		frm[method] = function (...args) {
			return with_sales_order_loading(async () => {
				const result = await original.apply(this, args);
				// Keep the indicator through follow-up requests and browser rendering.
				await new Promise((resolve) => frappe.after_ajax(resolve));
				await new Promise((resolve) => setTimeout(resolve, 0));
				return result;
			});
		};
	}
}

function finish_sales_order_inline_edit(frm) {
	const state = frm.__srv_inline_edit;
	if (!state) return;
	frm.save = state.save;
	for (const [fieldname, properties] of Object.entries(state.parent_fields)) {
		for (const [property, value] of Object.entries(properties)) {
			frm.set_df_property(fieldname, property, value);
		}
	}
	const grid = frm.fields_dict.items.grid;
	for (const [fieldname, properties] of Object.entries(state.item_fields)) {
		for (const [property, value] of Object.entries(properties)) {
			grid.update_docfield_property(fieldname, property, value);
		}
	}
	delete frm.__srv_inline_edit;
}

async function save_sales_order_inline_edit(frm) {
	const state = frm.__srv_inline_edit;
	if (!state || state.saving) return;
	state.saving = true;
	frappe.dom.freeze(__("Loading…"));
	try {
		// Wait for item details, UOM and price requests triggered by inline edits.
		await new Promise((resolve) => frappe.after_ajax(resolve));
		await frappe.call({
			method: "srv_erp.selling.sales_order_admin.update_order_items",
			args: {
				name: frm.doc.name, brand: frm.doc.brand_filter, modified: state.modified,
				items: (frm.doc.items || []).map((row) => ({
					docname: state.row_names.has(row.name) ? row.name : null,
					...Object.fromEntries(sales_order_inline_item_fields.map((key) => [key, row[key]])),
				})),
			},
		});
		finish_sales_order_inline_edit(frm);
		await frm.reload_doc();
	} catch (error) {
		// Frappe displays structured server errors itself. HTML responses (for
		// example a server error page) need a fallback; never render that HTML.
		if (!error?.responseJSON?._server_messages) {
			frappe.msgprint({
				title: __("Sales Order update failed"),
				indicator: "red",
				message: frm.__srv_inline_edit
					? __("Could not save your changes. Your edits are still available. Please try again. If the problem continues, contact your administrator.")
					: __("The update was saved, but the order could not be reloaded. Please reload the page to see the saved order."),
			});
		}
	} finally {
		state.saving = false;
		frappe.dom.unfreeze();
	}
}

function can_edit_approved_sales_order(frm) {
	return frm.doc.docstatus === 1 && (frappe.session.user === "Administrator" ||
		(frappe.user_roles || []).includes("edit approved order"));
}

function start_sales_order_inline_edit(frm) {
	if (!can_edit_approved_sales_order(frm)) return;
	if (frm.__srv_inline_edit) return;
	const grid = frm.fields_dict.items.grid;
	const properties = (df) => ({ read_only: df.read_only, allow_on_submit: df.allow_on_submit });
	const state = frm.__srv_inline_edit = {
		save: frm.save, name: frm.doc.name, modified: frm.doc.modified,
		row_names: new Set((frm.doc.items || []).map((row) => row.name)),
		parent_fields: {}, item_fields: {},
	};
	for (const fieldname of ["brand_filter", "items"]) {
		state.parent_fields[fieldname] = properties(frm.fields_dict[fieldname].df);
		frm.set_df_property(fieldname, "allow_on_submit", 1);
		frm.set_df_property(fieldname, "read_only", 0);
	}
	for (const fieldname of sales_order_inline_item_fields) {
		const df = grid.docfields.find((field) => field.fieldname === fieldname);
		state.item_fields[fieldname] = properties(df);
		grid.update_docfield_property(fieldname, "allow_on_submit", 1);
		grid.update_docfield_property(fieldname, "read_only", 0);
	}
	// Route the toolbar and keyboard Save actions through the guarded service.
	frm.save = () => save_sales_order_inline_edit(frm);
	frm.__srv_hide_fully_delivered_items = false;
	frm.refresh_field("brand_filter");
	refresh_sales_order_items_grid(frm);
	setup_sales_order_inline_edit(frm);
	frappe.utils.scroll_to(frm.fields_dict.brand_filter.$wrapper, true);
}

function setup_sales_order_inline_edit(frm) {
	if (frm.__srv_inline_edit && frm.__srv_inline_edit.name !== frm.doc.name) {
		finish_sales_order_inline_edit(frm);
	}
	if (!can_edit_approved_sales_order(frm)) return;
	frm.remove_custom_button(__("Update Items"));
	frm.remove_custom_button(__("Edit Order"));
	frm.remove_custom_button(__("Save Changes"));
	frm.remove_custom_button(__("Cancel"));
	if (frm.__srv_inline_edit) {
		frm.add_custom_button(__("Cancel"), async () => {
			if (frm.__srv_inline_edit.saving) return;
			finish_sales_order_inline_edit(frm);
			await frm.reload_doc();
		});
		frm.page.set_primary_action(__("Save Changes"), () => save_sales_order_inline_edit(frm));
	} else {
		frm.add_custom_button(__("Edit Order"), () => start_sales_order_inline_edit(frm));
	}
}

function setup_sales_order_brand_filter(frm) {
	// Submitted orders use a separate grid in ERPNext's Update Items dialog.
	$(document)
		.off("frappe.ui.Dialog:shown.srv_sales_order_brand")
		.on("frappe.ui.Dialog:shown.srv_sales_order_brand", () => {
			if (window.cur_frm !== frm) return;
			const dialog = window.cur_dialog;
			const grid = dialog?.fields_dict?.trans_items?.grid;
			if (!grid || typeof dialog.update_items !== "function") return;

			const item_field = grid.docfields.find((df) => df.fieldname === "item_code");
			if (!item_field || item_field.__srv_brand_filter) return;
			const original_query = item_field.get_query;
			item_field.get_query = function (...args) {
				const brand = frm.doc[sales_order_brand_field];
				if (!brand) return original_query?.apply(this, args) || {};
				return {
					query: "srv_erp.selling.sales_order.get_brand_filtered_items",
					filters: { brand, is_sales_item: 1 },
				};
			};
			item_field.__srv_brand_filter = true;
			grid.get_field("item_code").get_query = item_field.get_query;
			grid.refresh();
		});

	const get_query = function () {
		const brand = frm.doc[sales_order_brand_field];
		if (!brand) {
			return {};
		}

		return {
			query: "srv_erp.selling.sales_order.get_brand_filtered_items",
			filters: {
				brand: brand,
			},
		};
	};
	frm.set_query("item_code", "items", get_query);

	// Controls created during onload retain their own query even after set_query.
	const grid = frm.fields_dict.items.grid;
	for (const row of grid.grid_rows || []) {
		const controls = [
			row.on_grid_fields_dict?.item_code,
			row.grid_form?.fields_dict?.item_code,
		];
		for (const control of controls) {
			if (!control) continue;
			control.get_query = get_query;
			if (control.$input) control.$input.cache = {};
			if (control.awesomplete) control.awesomplete.list = [];
		}
	}
}

async function validate_item_varient_brand(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	if (!row || !row.item_code) {
		return;
	}

	const brand = frm.doc[sales_order_brand_field];

	if (brand) {
		const response = await frappe.call({
			method: "srv_erp.selling.sales_order.validate_sales_order_item_brand",
			args: {
				item_code: row.item_code,
				brand: brand,
			},
		});

		const result = response.message;

		if (!result || !result.allowed) {
			const entered_item = row.item_code;
			await frappe.model.set_value(cdt, cdn, "item_code", "");
			frappe.msgprint({
				title: __("Invalid Item"),
				message: __(
					"Item <b>{0}</b> Is not Allowed <b>{1}</b>, Sale Order only allowed <b>{2}</b>.",
					[entered_item, result?.reason || __("another brand"), brand]
				),
				indicator: "red",
			});
			return;
		}
	}
}

function get_order_discount_percentage(frm) {
	const rows = frm.doc[sales_order_discount_table_field];
	if (Array.isArray(rows)) {
		return rows.reduce(
			(total, row) => total + flt(row[sales_order_discount_percentage_field]),
			0
		);
	}
	return flt(frm.doc[legacy_order_discount_field]);
}

function validate_order_discount_percentage(total) {
	return total >= 0 && total <= 100;
}

function parse_order_discount_percentage(value) {
	const normalized = String(value ?? "")
		.trim()
		.replace(/%$/, "")
		.replace(/,/g, "");
	if (!normalized) {
		return 0;
	}

	const percentage = Number(normalized);
	return Number.isFinite(percentage) ? percentage : null;
}

function show_order_discount_validation_error(frm) {
	const now = Date.now();
	if (now - (frm.__srv_discount_validation_message_at || 0) < 1000) {
		return;
	}

	frm.__srv_discount_validation_message_at = now;
	frappe.msgprint({
		title: __("Invalid Discount"),
		message: __("Total discount from all Discount rows must be between 0 and 100%."),
		indicator: "red",
	});
}

function hide_standard_sales_order_totals(frm) {
	hidden_standard_total_fields.forEach((fieldname) => {
		if (frm.fields_dict?.[fieldname]) {
			frm.toggle_display(fieldname, false);
		}
	});
}

function apply_order_discount_total(frm, total) {
	if (!validate_order_discount_percentage(total)) {
		return false;
	}

	// Keep the legacy field in sync for the existing rate/tax integration,
	// but do not refresh the complete form while a grid editor is committing.
	if (Object.prototype.hasOwnProperty.call(frm.doc, legacy_order_discount_field)) {
		frm.doc[legacy_order_discount_field] = total;
	}
	if (Object.prototype.hasOwnProperty.call(frm.doc, sales_order_discount_total_field)) {
		frm.doc[sales_order_discount_total_field] = total;
		frm.refresh_field(sales_order_discount_total_field);
	}
	render_order_discount_breakdown(frm);
	return true;
}

function get_order_discount_amounts(frm, total = get_order_discount_percentage(frm)) {
	// This is an order-level discount. ERPNext's Grand Total is the amount
	// before this discount, so Net Amount must be calculated directly from it.
	const amount_before_discount = flt(frm.doc.grand_total ?? frm.doc.total);
	const discount_amount = flt(amount_before_discount * (total / 100));
	const amount_after_discount = Math.max(amount_before_discount - discount_amount, 0);

	return {
		amount_before_discount,
		discount_amount,
		amount_after_discount,
	};
}

function render_order_discount_breakdown(frm) {
	const field = frm.fields_dict?.[sales_order_discount_breakdown_field];
	if (!field?.$wrapper) {
		return;
	}

	const rows = (frm.doc[sales_order_discount_table_field] || []).filter(
		(row) => row.discount_name || flt(row[sales_order_discount_percentage_field])
	);
	const total = get_order_discount_percentage(frm);
	const amounts = get_order_discount_amounts(frm, total);
	const currency = frm.doc.currency || frappe.defaults.get_default("currency");
	const grand_total = format_currency(flt(frm.doc.grand_total || frm.doc.total), currency);
	const discount_amount = format_currency(amounts.discount_amount, currency);
	const amount_after_discount = format_currency(amounts.amount_after_discount, currency);
	const row_html = rows.length
		? rows
				.map((row) => {
					const name = frappe.utils.escape_html(row.discount_name || __("Discount"));
					const percentage = flt(row[sales_order_discount_percentage_field], 2).toFixed(2);
					return `<div class="d-flex justify-content-between py-1">
						<span>${name}</span><span>${percentage}%</span>
					</div>`;
				})
				.join("")
		: `<div class="text-muted py-1">${__("No discount applied")}</div>`;

	field.$wrapper.html(`
		<div class="srv-order-discount-breakdown mt-2">
			<div class="d-flex justify-content-between py-1">
				<span>${__("Grand Total")}</span><span>${grand_total}</span>
			</div>
			<div class="font-weight-bold border-top pt-2 mt-2 mb-2">${__("Discount Breakdown")}</div>
			${row_html}
			<div class="d-flex justify-content-between border-top pt-2 mt-1">
				<span>${__("Total Discount")}</span><span>${flt(total, 2).toFixed(2)}%</span>
			</div>
			<div class="d-flex justify-content-between mt-3 py-1 text-muted">
				<span>${__("Discount Amount")}</span><span>- ${discount_amount}</span>
			</div>
			<div class="d-flex justify-content-between border-top mt-2 pt-2 pb-3 mb-3 font-weight-bold">
				<span>${__("Net Amount")}</span><span>${amount_after_discount}</span>
			</div>
		</div>
	`);
}

function sync_order_discount_table(frm) {
	const total = get_order_discount_percentage(frm);
	if (!validate_order_discount_percentage(total)) {
		show_order_discount_validation_error(frm);
		return false;
	}

	return apply_order_discount_total(frm, total);
}

function setup_order_discount_input_commit(frm) {
	const grid = frm.fields_dict[sales_order_discount_table_field]?.grid;
	const $wrapper = grid?.wrapper;
	if (!$wrapper?.length) {
		return;
	}

	$wrapper
		.off(".srvOrderDiscount")
		.on(
			"input.srvOrderDiscount",
			`[data-fieldname="${sales_order_discount_percentage_field}"] input`,
			(event) => {
				const $input = $(event.currentTarget);
				const row_name = $input.closest(".grid-row").attr("data-name");
				const row = (frm.doc[sales_order_discount_table_field] || []).find(
					(item) => item.name === row_name
				);
				if (!row) {
					return;
				}

				const percentage = parse_order_discount_percentage($input.val());
				if (percentage === null) {
					return;
				}

				row[sales_order_discount_percentage_field] = percentage;
				row.__unsaved = 1;
				frm.dirty();

				const total = get_order_discount_percentage(frm);
				if (!validate_order_discount_percentage(total)) {
					show_order_discount_validation_error(frm);
					return;
				}

				if (Object.prototype.hasOwnProperty.call(frm.doc, legacy_order_discount_field)) {
					frm.doc[legacy_order_discount_field] = total;
				}
				if (Object.prototype.hasOwnProperty.call(frm.doc, sales_order_discount_total_field)) {
					frm.doc[sales_order_discount_total_field] = total;
				}
				render_order_discount_breakdown(frm);
			}
		)
		.on("focusin.srvOrderDiscount", `[data-fieldname="${sales_order_discount_percentage_field}"] input`, (event) => {
			event.currentTarget.style.textAlign = "right";
		});
}

function is_sales_order_closed(frm) {
	return frm.doc.docstatus === 1 && frm.doc.status === "Closed";
}

function refresh_closed_sales_order_indicator(frm) {
	if (is_sales_order_closed(frm)) {
		frm.page.set_indicator(__("Closed"), "gray");
		frm.dashboard.set_headline_alert(
			__(
				"This Sales Order is Closed. No further Delivery Notes or Sales Invoices can be created until it is re-opened."
			),
			"gray",
			true
		);
		frm.__srv_closed_indicator_shown = true;
		return;
	}

	if (frm.__srv_closed_indicator_shown) {
		frm.page.clear_indicator();
		frm.dashboard.clear_headline();
		frm.__srv_closed_indicator_shown = false;
	}
}

function refresh_sales_order_delivery_indicator(frm) {
	const complete =
		frm.doc.docstatus === 1 &&
		frm.doc.delivery_status === "Fully Delivered" &&
		!["Closed", "On Hold", "Cancelled"].includes(frm.doc.status);
	if (complete) {
		frm.page.set_indicator(__("Complete (Delivered)"), "blue");
		frm.__srv_delivery_indicator_shown = true;
	} else if (frm.__srv_delivery_indicator_shown) {
		// Restore the regular indicator when a delivery is cancelled/returned.
		if (!is_sales_order_closed(frm)) frm.toolbar.set_indicator();
		frm.__srv_delivery_indicator_shown = false;
	}
}

function setup_sales_order_productivity_actions(frm) {
	frm.add_custom_button(
		__("Quick Item"),
		() => window.srv_erp_shortcuts?.create_item(frm),
		__("Create")
	);
}

function get_items_requiring_approval(frm) {
	return (frm.doc.items || [])
		.filter((row) => cint(row.custom_item_requires_approval))
		.map((row) => row.item_code)
		.filter(Boolean);
}

function sales_order_item_approval_boot() {
	return frappe.boot.srv_erp_sales_order_item_approval || {};
}

function user_cannot_self_approve(frm) {
	const boot = sales_order_item_approval_boot();
	if (boot.allow_self_approval) {
		return false;
	}
	return frm.doc.owner === frappe.session.user && frappe.session.user !== "Administrator";
}

function refresh_sales_order_item_approval_indicator(frm) {
	// Draft preparation and autosaves stay quiet. Show approval guidance once
	// the user has explicitly sent the saved order for review.
	if (!frm.doc.custom_order_sent_for_review) 
		return;
	if (frm.doc.docstatus !== 0) {
		return;
	}

	const items = get_items_requiring_approval(frm);
	const required = items.length > 0;
	const is_pending = frm.doc.workflow_state === "Pending";
	const is_rejected = frm.doc.workflow_state === "Rejected";
	if (is_pending && frm.doc.brand_filter === "SRV") {
		frm.dashboard.set_headline_alert(
			__("SRV orders can be submitted without Administrator approval."), "blue", true
		);
		return;
	}
	if (is_pending && frm.doc.brand_filter && frappe.session.user !== "Administrator") {
		frm.dashboard.set_headline_alert(
			__("This brand requires approval by Administrator before the Sales Order can be submitted."),
			"orange", true
		);
		return;
	}

	if (is_pending) {
		frm.page.set_indicator(__("Pending"), "orange");
	} else if (is_rejected) {
		frm.page.set_indicator(__("Rejected"), "red");
	}

	// Pending and the current user cannot approve it themselves: tell them why
	// the Approve action is not available (Frappe hides it silently).
	if (is_pending && user_cannot_self_approve(frm)) {
		const approver_role = sales_order_item_approval_boot().approver_role;
		const role_hint = approver_role
			? __("someone with the {0} role", [approver_role])
			: __("another approver");
		frm.dashboard.set_headline_alert(
			__("You cannot approve your own Sales Order. Ask {0} to review it.", [role_hint]),
			"orange",
			true
		);
		return;
	}

	if (!required) {
		return;
	}

	const item_list = items.join(", ");
	let message;

	if (is_pending) {
		message = __("Waiting for approval of new item(s): {0}.", [item_list]);
	} else if (is_rejected) {
		message = __(
			"New item(s) were rejected: {0}. Edit the items and send for approval again.",
			[item_list]
		);
	} else {
		message = __("New item(s) need approval before this Sales Order can be submitted: {0}.", [
			item_list,
		]);
	}

	frm.dashboard.set_headline_alert(message, is_rejected ? "red" : "orange", true);
}

async function apply_brand_schedule_delivery_date(frm) {
	if (!frm?.doc || frm.doc.docstatus !== 0) {
		return;
	}

	const brand = frm.doc[sales_order_brand_field];
	const request_id = (frm.__srv_brand_schedule_req_id =
		(frm.__srv_brand_schedule_req_id || 0) + 1);

	if (!brand) {
		return;
	}

	const response = await frappe.call({
		method: "srv_erp.selling.sales_order.get_next_brand_available_date",
		args: { brand },
	});

	if (
		request_id !== frm.__srv_brand_schedule_req_id ||
		frm.doc.docstatus !== 0 ||
		frm.doc[sales_order_brand_field] !== brand
	) {
		return;
	}

	if (response?.message) {
		await frm.set_value("delivery_date", response.message);
	}
}

frappe.ui.form.on("Sales Order", {
	setup(frm) {
		setup_sales_order_loading(frm);
		setup_sales_order_brand_filter(frm);
	},
	onload(frm) {
		frm.__srv_hide_fully_delivered_items = false;
		setup_delivery_item_filter(frm);
		setup_sales_order_brand_filter(frm);
	},
	onload_post_render(frm) {
		// Run after the legacy selling controller has installed its default queries.
		frappe.after_ajax(() => setup_sales_order_brand_filter(frm));
	},
	refresh(frm) {
		setup_sales_order_inline_edit(frm);
		setup_sales_order_productivity_actions(frm);
		refresh_closed_sales_order_indicator(frm);
		refresh_sales_order_item_approval_indicator(frm);
		refresh_sales_order_delivery_indicator(frm);
		refresh_current_stock(frm);
		setup_delivery_item_filter(frm);
		setup_sales_order_brand_filter(frm);
		refresh_sales_order_items_grid(frm);
		add_delivery_item_filter_button(frm);
		setup_order_discount_input_commit(frm);
		hide_standard_sales_order_totals(frm);
		render_order_discount_breakdown(frm);
	},
	srv_order_review_ready(frm) {
		refresh_sales_order_item_approval_indicator(frm);
	},

	async brand_filter(frm) {
		setup_sales_order_brand_filter(frm);
		await apply_brand_schedule_delivery_date(frm);
	},

	branding_type(frm) {
		copy_parent_value_to_items(frm, "branding_type");
	},

	color(frm) {
		copy_parent_value_to_items(frm, "color");
	},

	marketed_by(frm) {
		copy_parent_value_to_items(frm, "marketed_by");
	},
});

frappe.ui.form.on("Sales Order Discount Detail", {
	discount_percentage(frm, cdt, cdn) {
		return sync_order_discount_table(frm, cdt, cdn);
	},
	srv_discounts_add(frm, cdt, cdn) {
		return sync_order_discount_table(frm, cdt, cdn);
	},
	srv_discounts_remove(frm, cdt, cdn) {
		return sync_order_discount_table(frm, cdt, cdn);
	},
});

frappe.ui.form.on("Sales Order Item", {
	items_add(frm, cdt, cdn) {
		refresh_pending_qty(frm, cdt, cdn);
	},

	async item_code(frm, cdt, cdn) {
		await validate_item_varient_brand(frm, cdt, cdn);
		set_item_attribute_defaults(frm, cdt, cdn);
		frappe.after_ajax(() => {
			apply_sales_order_uom(frm, cdt, cdn);
		});

		schedule_current_stock_refresh(frm);
	},

	warehouse(frm) {
		schedule_current_stock_refresh(frm);
	},

	uom(frm, cdt, cdn) {
		const row = locals[cdt][cdn];

		if (!row || !row.__srv_sales_order_uom) {
			return;
		}

		const allowed_uom = row.__srv_sales_order_uom;

		if (row.uom !== allowed_uom) {
			frappe.model.set_value(cdt, cdn, "uom", allowed_uom);
		}

		set_sales_order_uom_editability(frm, cdt, cdn, false);
	},

	branding_type(frm, cdt, cdn) {
		copy_item_value_to_all_rows(frm, cdt, cdn, "branding_type");
	},

	color(frm, cdt, cdn) {
		copy_item_value_to_all_rows(frm, cdt, cdn, "color");
	},

	marketed_by(frm, cdt, cdn) {
		copy_item_value_to_all_rows(frm, cdt, cdn, "marketed_by");
	},

	price_list_rate: schedule_rate_discount,

	srv_discount_percentage(frm, cdt, cdn) {
		validate_discount_percentage(cdt, cdn);
		apply_rate_discount(frm, cdt, cdn);
	},

	discount_percentage: schedule_rate_discount,
	discount_amount: schedule_rate_discount,

	rate(frm, cdt, cdn) {
		const row = locals[cdt][cdn];

		if (!row.__applying_srv_rate_discount) {
			schedule_rate_discount(frm, cdt, cdn);
		}
	},

	qty(frm, cdt, cdn) {
		refresh_discount_calculated_fields(frm, cdt, cdn);
		refresh_pending_qty(frm, cdt, cdn);
	},

	delivered_qty: refresh_pending_qty,
});
