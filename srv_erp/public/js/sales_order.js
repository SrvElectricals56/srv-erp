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
				if (!brand) {
					const query = original_query?.apply(this, args) || {};
					const filters = query.filters || {};
					if (Array.isArray(filters)) {
						query.filters = [...filters, ["Item", "has_variants", "=", 0]];
					} else {
						query.filters = { ...filters, has_variants: 0 };
					}
					return query;
				}
				return {
					query: "srv_erp.selling.sales_order.get_brand_filtered_items",
					filters: { brand, is_sales_item: 1, has_variants: 0 },
				};
			};
			item_field.__srv_brand_filter = true;
			grid.get_field("item_code").get_query = item_field.get_query;
			grid.refresh();
		});

	const get_query = function () {
		const brand = frm.doc[sales_order_brand_field];
		if (!brand) {
			return { filters: { has_variants: 0, is_sales_item: 1, disabled: 0 } };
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
	if (total < 0 || total > 100) {
		frappe.throw(__("Total discount from all Discount rows must be between 0 and 100%."));
	}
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
	return Number.isFinite(percentage) ? percentage : 0;
}

function hide_standard_sales_order_totals(frm) {
	hidden_standard_total_fields.forEach((fieldname) => {
		if (frm.fields_dict?.[fieldname]) {
			frm.toggle_display(fieldname, false);
		}
	});
}

function apply_order_discount_total(frm, total) {
	validate_order_discount_percentage(total);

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
}

function get_order_discount_amounts(frm, total = get_order_discount_percentage(frm)) {
	const rounded_total = frm.doc.disable_rounded_total ? null : frm.doc.rounded_total;
	const amount_after_discount = flt(
		[rounded_total, frm.doc.grand_total, frm.doc.total].find(
			(value) => value !== undefined && value !== null && value !== ""
		)
	);

	if (total <= 0) {
		return {
			amount_before_discount: amount_after_discount,
			discount_amount: 0,
			amount_after_discount,
		};
	}

	let amount_before_discount = 0;
	if (total < 100) {
		// Item rates and ERP totals are already discounted. Reconstruct the
		// pre-discount rounded value so the summary does not subtract twice.
		amount_before_discount = amount_after_discount / (1 - total / 100);
	} else {
		// A 100% discount leaves no final amount to reverse-calculate from.
		amount_before_discount = (frm.doc.items || []).reduce((sum, row) => {
			const rate = flt(row[sales_order_base_rate_field] || row.rate);
			return sum + flt(row.qty) * rate;
		}, 0);
	}

	return {
		amount_before_discount,
		discount_amount: Math.max(amount_before_discount - amount_after_discount, 0),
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
	const amount_before_discount = format_currency(amounts.amount_before_discount, currency);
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
			<div class="d-flex justify-content-between py-1 mb-2">
				<span>${__("Rounded Total Before Discount")}</span><span>${amount_before_discount}</span>
			</div>
			<div class="font-weight-bold border-top pt-2 mb-2">${__("Discount Breakdown")}</div>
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

function sync_order_discount_table(frm, cdt, cdn) {
	const edited_row = cdt && cdn ? locals[cdt]?.[cdn] : null;
	const committed_percentage = edited_row
		? flt(edited_row[sales_order_discount_percentage_field])
		: null;
	const total = get_order_discount_percentage(frm);
	apply_order_discount_total(frm, total);

	if (!edited_row || committed_percentage === null) {
		return;
	}

	// The ERP keyboard-navigation layer can move to a new grid row during the
	// Percent control's blur event. Preserve the value that Frappe already
	// committed, then refresh only that cell (never the complete table).
	clearTimeout(frm.__srv_discount_commit_timer);
	frm.__srv_discount_commit_timer = setTimeout(() => {
		const row = locals[cdt]?.[cdn];
		if (!row) {
			return;
		}

		if (flt(row[sales_order_discount_percentage_field]) !== committed_percentage) {
			row[sales_order_discount_percentage_field] = committed_percentage;
			row.__unsaved = 1;
			frm.dirty();
		}

		const grid = frm.fields_dict[sales_order_discount_table_field]?.grid;
		grid?.get_row(cdn)?.refresh_field(sales_order_discount_percentage_field);
		apply_order_discount_total(frm, get_order_discount_percentage(frm));
	}, 100);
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
			"input.srvOrderDiscount change.srvOrderDiscount",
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
				validate_order_discount_percentage(
					get_order_discount_percentage(frm) -
						flt(row[sales_order_discount_percentage_field]) +
						percentage
				);
				row[sales_order_discount_percentage_field] = percentage;
				row.__unsaved = 1;
				frm.dirty();

				if (event.type === "input") {
					const total = get_order_discount_percentage(frm);
					if (Object.prototype.hasOwnProperty.call(frm.doc, legacy_order_discount_field)) {
						frm.doc[legacy_order_discount_field] = total;
					}
					if (
						Object.prototype.hasOwnProperty.call(frm.doc, sales_order_discount_total_field)
					) {
						frm.doc[sales_order_discount_total_field] = total;
					}
					render_order_discount_breakdown(frm);
					return;
				}

				apply_order_discount_total(frm, get_order_discount_percentage(frm));
			}
		);
}

function copy_discount_to_items(frm, discount_percentage = get_order_discount_percentage(frm)) {
	const updates = (frm.doc.items || []).map((row) =>
		frappe.model.set_value(
			row.doctype,
			row.name,
			"srv_discount_percentage",
			discount_percentage
		)
	);

	Promise.all(updates).then(() => frm.refresh_field("items"));
}

function set_item_discount_default(frm, cdt, cdn) {
	frappe.model.set_value(
		cdt,
		cdn,
		"srv_discount_percentage",
		get_order_discount_percentage(frm)
	);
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

function set_sales_order_approval_message(frm, message, color) {
	frm.layout.message.find(".srv-order-approval-message").closest(".form-message").remove();
	frm.dashboard.set_headline_alert(
		`<span class="srv-order-approval-message">${frappe.utils.escape_html(message)}</span>`,
		color
	);
}

function refresh_sales_order_item_approval_indicator(frm) {
	frm.layout.message.find(".srv-order-approval-message").closest(".form-message").remove();
	if (frm.is_new() || frm.is_dirty()) {
		frm.page.set_indicator(__("Not Saved"), "orange");
		return;
	}
	if (frm.doc.docstatus !== 0) {
		return;
	}

	const items = get_items_requiring_approval(frm);
	const required = items.length > 0;
	const is_pending = frm.doc.workflow_state === "Pending";
	const is_rejected = frm.doc.workflow_state === "Rejected";
	if (is_pending && frm.doc.brand_filter === "SRV") {
		set_sales_order_approval_message(frm,
			__("SRV orders can be submitted without Administrator approval."), "blue", true
		);
		return;
	}
	if (is_pending && frm.doc.brand_filter && frappe.session.user !== "Administrator") {
		set_sales_order_approval_message(frm,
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
		set_sales_order_approval_message(frm,
			__("You cannot approve your own Sales Order. Ask {0} to review it.", [role_hint]),
			"orange",
			true
		);
		return;
	}

	if (!required) {
		return;
	}

	const item_list = [...new Set(items)].join(", ");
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

	set_sales_order_approval_message(frm, message, is_rejected ? "red" : "orange", true);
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

function setup_sales_order_delivery_date_requirement(frm) {
	frm.set_df_property("delivery_date", "reqd", 1);
	frm.refresh_field("delivery_date");
}

frappe.ui.form.on("Sales Order", {
	setup(frm) {
		setup_sales_order_brand_filter(frm);
	},
	onload(frm) {
		setup_sales_order_delivery_date_requirement(frm);
		frm.__srv_hide_fully_delivered_items = false;
		setup_delivery_item_filter(frm);
		setup_sales_order_brand_filter(frm);
	},
	onload_post_render(frm) {
		// Run after the legacy selling controller has installed its default queries.
		frappe.after_ajax(() => setup_sales_order_brand_filter(frm));
	},
	custom_discount__as_per_list(frm) {
		copy_discount_to_items(frm);
	},
	refresh(frm) {
		setup_sales_order_delivery_date_requirement(frm);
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
		set_item_discount_default(frm, cdt, cdn);
		refresh_pending_qty(frm, cdt, cdn);
	},

	async item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row?.item_code) {
			return;
		}
		await validate_item_varient_brand(frm, cdt, cdn);
		set_item_attribute_defaults(frm, cdt, cdn);
		frappe.after_ajax(() => {
			set_item_discount_default(frm, cdt, cdn);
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
