/* global erpnext */

const sales_order_brand_field = "brand_filter";
let srv_brand_item_attribute_schema_promise;
const sales_order_attribute_fields = ["branding_type", "color", "marketed_by"];
const sales_order_rate_discount_field = "srv_discount_percentage";
const sales_order_sale_discount_field = "srv_sale_discount_percentage";
const sales_order_base_rate_field = "srv_rate_before_discount";
const sales_order_last_discount_field = "srv_last_discount_percentage";
const sales_order_last_sale_discount_field = "srv_last_sale_discount_percentage";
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

function validate_discount_percentage(
	cdt,
	cdn,
	fieldname = sales_order_rate_discount_field,
	label = "Discount (%) on Rate"
) {
	const row = locals[cdt][cdn];
	const discount_percentage = flt(row[fieldname]);

	if (discount_percentage < 0 || discount_percentage > 100) {
		frappe.model.set_value(cdt, cdn, fieldname, 0);
		frappe.throw(__("{0} must be between 0 and 100.", [__(label)]));
	}
}

function get_item_discount_factor(discount_percentage = 0, sale_discount_percentage = 0) {
	return (1 - flt(discount_percentage) / 100) * (1 - flt(sale_discount_percentage) / 100);
}

function get_previous_discounted_rate(row) {
	const base_rate = flt(row[sales_order_base_rate_field]);
	const discount_percentage = flt(row[sales_order_last_discount_field]);
	const sale_discount_percentage = flt(row[sales_order_last_sale_discount_field]);

	if (!base_rate || (!discount_percentage && !sale_discount_percentage)) {
		return null;
	}

	return flt(
		base_rate * get_item_discount_factor(discount_percentage, sale_discount_percentage),
		precision("rate", row)
	);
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
		base_rate *
			get_item_discount_factor(
				row[sales_order_rate_discount_field],
				row[sales_order_sale_discount_field]
			),
		precision("rate", row)
	);
}

function apply_rate_discount(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const discount_percentage = flt(row[sales_order_rate_discount_field]);
	const sale_discount_percentage = flt(row[sales_order_sale_discount_field]);
	const last_discount_percentage = flt(row[sales_order_last_discount_field]);
	const last_sale_discount_percentage = flt(row[sales_order_last_sale_discount_field]);
	let base_rate = flt(row[sales_order_base_rate_field]);

	if (row.__applying_srv_rate_discount) {
		return;
	}

	if (discount_percentage || sale_discount_percentage) {
		if (!base_rate || (flt(row.rate) && !is_previous_discounted_rate(row))) {
			base_rate = flt(row.rate);
		}

		// Item details load asynchronously. Do not turn an unloaded rate into
		// a zero selling rate (ERPNext interprets that as a 100% discount).
		if (
			!base_rate &&
			!flt(row.rate) &&
			!last_discount_percentage &&
			!last_sale_discount_percentage
		) {
			return;
		}

		const target_rate = calculate_discounted_rate(row, base_rate);
		if (
			Math.abs(flt(row.rate) - target_rate) <= 0.000001 &&
			Math.abs(flt(row[sales_order_base_rate_field]) - base_rate) <= 0.000001 &&
			last_discount_percentage === discount_percentage &&
			last_sale_discount_percentage === sale_discount_percentage
		) {
			return;
		}

		row.__applying_srv_rate_discount = true;

		frappe.model
			.set_value(cdt, cdn, {
				[sales_order_base_rate_field]: base_rate,
				rate: target_rate,
				[sales_order_last_discount_field]: discount_percentage,
				[sales_order_last_sale_discount_field]: sale_discount_percentage,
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
				[sales_order_last_sale_discount_field]: 0,
			})
			.then(() => {
				row.__applying_srv_rate_discount = false;
				refresh_discount_calculated_fields(frm, cdt, cdn);
			});

		return;
	}

	if (base_rate || last_discount_percentage || last_sale_discount_percentage) {
		frappe.model.set_value(cdt, cdn, {
			[sales_order_base_rate_field]: 0,
			[sales_order_last_discount_field]: 0,
			[sales_order_last_sale_discount_field]: 0,
		});
	}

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
		.filter((row) => row.name && row.item_code)
		.map((row) => ({
			name: row.name,
			item_code: row.item_code,
			warehouse: row.warehouse,
		}));

	if (!rows.length) {
		(frm.doc.items || []).forEach((row) => {
			row[sales_order_current_stock_field] = 0;
			refresh_field(sales_order_current_stock_field, row.name, "items");
		});
		return;
	}

	const request_id = (frm.__srv_current_stock_request_id || 0) + 1;

	frm.__srv_current_stock_request_id = request_id;

	frappe.call({
		method: "srv_erp.selling.sales_order_ui.get_sales_order_item_stock",
		args: { rows, company: frm.doc.company || null },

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

function has_sales_order_items(frm) {
	return Boolean((frm?.doc?.items || []).some((row) => Boolean(row.item_code)));
}

function toggle_sales_order_brand_filter_lock(frm) {
	if (!frm?.doc) {
		return;
	}
	const has_items = has_sales_order_items(frm);
	const field =
		frm.get_field?.(sales_order_brand_field) ||
		frm.fields_dict?.[sales_order_brand_field];

	if (!field) {
		return;
	}

	// Frappe hides read-only fields that have no value (status === "None").
	// Disable the Link input and action button directly so Select Brand stays visible.
	if (field.df && cint(field.df.read_only) && frm.doc.docstatus === 0) {
		frm.set_df_property?.(sales_order_brand_field, "read_only", 0);
	}

	if (field.$input) {
		field.$input.prop("disabled", has_items);
		field.$input.attr("aria-disabled", has_items ? "true" : "false");
	}
	if (has_items && field.awesomplete?.close) {
		field.awesomplete.close();
	}
	field.$input_area
		?.find?.(".link-btn")
		?.toggleClass?.("disabled", has_items)
		?.css?.("pointer-events", has_items ? "none" : "");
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

function add_create_brand_item_button(frm) {
	preload_create_brand_item_attribute_schema();
	const field = frm.fields_dict.brand_filter;
	if (!field?.$wrapper) return;

	const section = field.$wrapper.closest(".form-section");
	if (!section.length) return;
	section.css("position", "relative");
	if (section.find(".srv-create-brand-item").length) return;

	const button = $('<button type="button" class="btn btn-default btn-xs srv-create-brand-item" aria-keyshortcuts="Alt+3"></button>');
	button.text(__("Create Brand Item"));
	button.append($('<span class="srv-erp-grid-shortcut-hint" aria-hidden="true">').text("Alt+3"));
	button.on("click", () => open_create_brand_item_dialog(frm));
	button.css({
		position: "absolute",
		right: "16px",
		top: "34px",
		whiteSpace: "nowrap",
		zIndex: 2,
	});
	section.append(button);
}

function open_create_brand_item_dialog(frm) {
	if (frm.__srv_create_brand_item_dialog?.$wrapper?.is(":visible")) return;
	const dialog = new frappe.ui.Dialog({
		title: __("Create Brand Item"),
		fields: [
			{
				fieldname: "template_item",
				fieldtype: "Link",
				label: __("Item Code / Name"),
				options: "Item",
				reqd: 1,
				get_query: () => ({
					filters: { has_variants: 1, variant_based_on: "Item Attribute", disabled: 0 },
				}),
				onchange: () => load_create_brand_item_attributes(dialog),
			},
			{
				fieldname: "brand",
				fieldtype: "Link",
				label: __("Brand"),
				options: "Brand",
				default: frm.doc.brand_filter || "",
				reqd: 1,
				onchange: () => {
					if (dialog.get_value("template_item")) load_create_brand_item_attributes(dialog);
				},
			},
			{ fieldtype: "HTML", fieldname: "variant_attributes" },
		],
		size: "large",
		primary_action_label: __("Create"),
		primary_action: (values) => submit_create_brand_item(frm, dialog, values),
	});
	dialog.$wrapper.addClass("srv-create-brand-item-dialog");
	dialog.$wrapper.find(".modal-dialog").css({
		width: "min(88vw, 640px)",
		maxWidth: "none",
		margin: "1rem auto",
	});
	dialog.$wrapper.find(".modal-content").css({
		display: "flex",
		flexDirection: "column",
		height: "auto",
		maxHeight: "calc(100vh - 2rem)",
	});
	dialog.$wrapper.find(".modal-header, .modal-footer").css({ flex: "0 0 auto" });
	dialog.$wrapper.find(".modal-body").css({
		flex: "0 1 auto",
		minHeight: 0,
		overflowY: "auto",
	});
	dialog.$wrapper.find(".modal-body .form-group").css("margin-bottom", "8px");
	frm.__srv_create_brand_item_dialog = dialog;
	dialog.__srv_sales_order_frm = frm;
	const template_input = dialog.fields_dict.template_item?.$input;
	const template_awesomplete = template_input?.get(0)?.awesomplete;
	if (template_awesomplete) template_awesomplete.minChars = 1;
	dialog.$wrapper.one("shown.bs.modal", () => {
		template_input?.trigger("blur");
		template_awesomplete?.close();
	});
	dialog.show();
	load_initial_create_brand_item_attributes(dialog);
}

function get_initial_create_brand_item_attribute_schema() {
	if (!srv_brand_item_attribute_schema_promise) {
		srv_brand_item_attribute_schema_promise = new Promise((resolve, reject) => {
			frappe.call({
				method: "srv_erp.masters.dynamic_item.api.get_brand_item_attribute_schema",
				callback: (response) => resolve(response.message || []),
				error: (error) => {
					srv_brand_item_attribute_schema_promise = null;
					reject(error);
				},
			});
		});
	}
	return srv_brand_item_attribute_schema_promise;
}

function preload_create_brand_item_attribute_schema() {
	get_initial_create_brand_item_attribute_schema().catch(() => {});
}

function load_initial_create_brand_item_attributes(dialog) {
	const area = dialog.fields_dict.variant_attributes?.$wrapper;
	if (!area) return;

	// Render the company's standard variant fields synchronously so the dialog
	// never waits for an Item template or an RPC response before showing inputs.
	const fallback_attributes = ["Colour", "Packing", "Poly", "Box", "Material", "c"].map(
		(attribute) => ({ attribute, values: [], numeric_values: false, required: false })
	);
	dialog.__srv_initial_attribute_schema = fallback_attributes;
	render_create_brand_item_attribute_fields(dialog, fallback_attributes);

	get_initial_create_brand_item_attribute_schema()
		.then((attributes) => {
			if (!dialog.$wrapper.is(":visible")) return;
			dialog.__srv_initial_attribute_schema = attributes;
			if (dialog.get_value("template_item")) {
				load_create_brand_item_attributes(dialog);
				return;
			}

			// Update choices in place; rebuilding the FieldGroup while the user is
			// typing makes the modal flash and can steal focus.
			const values_by_attribute = new Map(
				attributes.map((attribute) => [attribute.attribute, attribute.values || []])
			);
			Object.entries(dialog.__srv_attribute_map || {}).forEach(([fieldname, name]) => {
				const config = dialog.__srv_attribute_fields[fieldname];
				if (config && values_by_attribute.has(name)) {
					config.values = values_by_attribute.get(name);
				}
			});
		})
		.catch(() => {
			// The visible fields remain usable even if loading allowed values fails.
		});
}

function render_create_brand_item_attribute_fields(dialog, attributes, preserved_values = {}) {
	const area = dialog.fields_dict.variant_attributes?.$wrapper;
	if (!area) return;
	area.empty();
	dialog.__srv_attribute_map = {};
	dialog.__srv_attribute_fields = {};
	dialog.__srv_attribute_form = null;

	const active_attributes = (attributes || []).filter(
		(attribute) => attribute.attribute && attribute.attribute.toLowerCase() !== "brand"
	);
	if (!active_attributes.length) {
		$('<div class="text-muted small srv-create-brand-item-status"></div>')
			.text(__("This template has no active variant attributes."))
			.appendTo(area);
		return;
	}

	const fields = [];
	const column_break_at = Math.ceil(active_attributes.length / 2);
	active_attributes.forEach((attribute, index) => {
		if (index === column_break_at) fields.push({ fieldtype: "Column Break" });

		const fieldname = `brand_item_attribute_${index}`;
		dialog.__srv_attribute_map[fieldname] = attribute.attribute;
		const numeric = Boolean(attribute.numeric_values);
		const has_complete_range =
			attribute.from_range !== null &&
			attribute.from_range !== undefined &&
			attribute.to_range !== null &&
			attribute.to_range !== undefined &&
			attribute.increment !== null &&
			attribute.increment !== undefined;
		const all_values_are_integers =
			has_complete_range &&
			flt(attribute.from_range) === cint(attribute.from_range) &&
			flt(attribute.to_range) === cint(attribute.to_range) &&
			flt(attribute.increment) === cint(attribute.increment);
		const fieldtype = numeric ? (all_values_are_integers ? "Int" : "Float") : "Data";
		const description = numeric && has_complete_range
			? __("Min Value: {0}, Max Value: {1}, in Increments of: {2}", [
				frappe.format(attribute.from_range, { fieldtype }, { inline: 1 }),
				frappe.format(attribute.to_range, { fieldtype }, { inline: 1 }),
				frappe.format(attribute.increment, { fieldtype }, { inline: 1 }),
			])
			: "";

		dialog.__srv_attribute_fields[fieldname] = { values: attribute.values || [] };
		fields.push({
			fieldname,
			fieldtype,
			label: __(attribute.attribute),
			default:
				preserved_values[attribute.attribute] ??
				attribute.default ??
				(!numeric && attribute.values?.length === 1 ? attribute.values[0] : ""),
			reqd: attribute.required ? 1 : 0,
			description,
		});
	});

	const body = $('<div class="srv-create-brand-item-attributes"></div>').appendTo(area);
	dialog.__srv_attribute_form = new frappe.ui.FieldGroup({ fields, body });
	dialog.__srv_attribute_form.make();
	dialog.$wrapper.find(".modal-body .form-group").css("margin-bottom", "8px");
	setup_create_brand_item_attribute_autocomplete(dialog);
}

function load_create_brand_item_attributes(dialog) {
	const template_item = dialog.get_value("template_item");
	const brand = dialog.get_value("brand");
	const area = dialog.fields_dict.variant_attributes?.$wrapper;
	if (!area) return;

	if (!template_item) {
		dialog.__srv_variant_options = null;
		if (dialog.__srv_initial_attribute_schema) {
			render_create_brand_item_attribute_fields(dialog, dialog.__srv_initial_attribute_schema);
		} else {
			load_initial_create_brand_item_attributes(dialog);
		}
		return;
	}

	const request_key = JSON.stringify([template_item, brand || ""]);
	if (dialog.__srv_variant_options?.template_item === template_item &&
		dialog.__srv_variant_options?.selected_brand === brand) return;
	if (dialog.__srv_loading_variant_key === request_key) return;

	const request_id = (dialog.__srv_attribute_request_id || 0) + 1;
	dialog.__srv_attribute_request_id = request_id;
	dialog.__srv_loading_variant_key = request_key;
	const current_values = {};
	Object.entries(dialog.__srv_attribute_map || {}).forEach(([fieldname, name]) => {
		current_values[name] = dialog.__srv_attribute_form?.get_value(fieldname) ?? "";
	});
	dialog.__srv_variant_options = null;

	frappe.call({
		method: "srv_erp.masters.dynamic_item.api.get_dynamic_variant_options",
		args: {
			template_item,
			selected_brand: brand,
			source_doctype: "Sales Order",
			source_field: "items",
		},
		callback: (response) => {
			if (
				request_id !== dialog.__srv_attribute_request_id ||
				!dialog.$wrapper.is(":visible") ||
				dialog.get_value("template_item") !== template_item ||
				dialog.get_value("brand") !== brand
			) {
				return;
			}

			dialog.__srv_loading_variant_key = null;
			const options = response.message;
			if (!options) {
				dialog.get_primary_btn().prop("disabled", false);
				dialog.__srv_pending_create_values = null;
				return;
			}

			render_create_brand_item_attribute_fields(
				dialog,
				options.template_attributes || options.attributes || [],
				current_values
			);
			dialog.__srv_variant_options = { ...options, template_item, selected_brand: brand };

			const pending_values = dialog.__srv_pending_create_values;
			if (
				pending_values &&
				pending_values.template_item === template_item &&
				pending_values.brand === brand
			) {
				dialog.__srv_pending_create_values = null;
				dialog.get_primary_btn().prop("disabled", false);
				submit_create_brand_item(dialog.__srv_sales_order_frm, dialog, pending_values);
			}
		},
		error: () => {
			if (request_id !== dialog.__srv_attribute_request_id || !dialog.$wrapper.is(":visible")) return;
			dialog.__srv_loading_variant_key = null;
			dialog.__srv_pending_create_values = null;
			dialog.get_primary_btn().prop("disabled", false);
		},
	});
}

function setup_create_brand_item_attribute_autocomplete(dialog) {
	Object.entries(dialog.__srv_attribute_fields || {}).forEach(([fieldname, config]) => {
		const field = dialog.__srv_attribute_form?.fields_dict?.[fieldname];
		if (!field || field.df.fieldtype !== "Data" || !field.$input?.length) return;

		const input = field.$input.get(0);
		$(field.input_area).addClass("ui-front");
		input.awesomplete = new Awesomplete(input, {
			minChars: 0,
			maxItems: 99,
			autoFirst: true,
			list: [],
		});
		input.field = field;
		field.$input
			.on("input.srv_create_brand_item", (event) => {
				const term = event.target.value.toLocaleLowerCase();
				input.awesomplete.list = config.values.filter((value) =>
					String(value).toLocaleLowerCase().includes(term)
				);
			})
			.on("focus.srv_create_brand_item", () => {
				field.$input.trigger("input");
			});
	});
}

function submit_create_brand_item(frm, dialog, values) {
	const options = dialog.__srv_variant_options;
	const options_are_current =
		options &&
		values.template_item === options.template_item &&
		values.brand === options.selected_brand &&
		values.brand === dialog.get_value("brand");
	if (!options_are_current) {
		if (!values.template_item || !values.brand) return;
		dialog.__srv_pending_create_values = values;
		dialog.get_primary_btn().prop("disabled", true);
		load_create_brand_item_attributes(dialog);
		return;
	}
	if (dialog.__srv_create_in_progress) return;

	const attributes = { Brand: values.brand };
	const attribute_values = dialog.__srv_attribute_form?.get_values() || {};
	Object.entries(dialog.__srv_attribute_map || {}).forEach(([fieldname, attribute]) => {
		if (
			attribute_values[fieldname] !== undefined &&
			attribute_values[fieldname] !== null &&
			attribute_values[fieldname] !== ""
		) {
			attributes[attribute] = attribute_values[fieldname];
		}
	});

	dialog.__srv_create_in_progress = true;
	dialog.get_primary_btn().prop("disabled", true);
	frappe.call({
		method: "srv_erp.masters.dynamic_item.api.create_sales_order_brand_item_variant",
		args: {
			payload: {
				template_item: values.template_item,
				attributes,
				uoms: [],
				source: {
					doctype: "Sales Order",
					fieldname: "items",
					document: frm.is_new() ? null : frm.doc.name,
				},
			},
		},
		callback: (response) => {
			dialog.__srv_create_in_progress = false;
			const result = response.message;
			if (!result) {
				dialog.get_primary_btn().prop("disabled", false);
				return;
			}
			dialog.hide();
			if (result.outcome === "existing") {
				srv_erp.dynamic_item.handle_result(result, frm, { fieldname: "items" });
				return;
			}
			const request_link = frappe.utils.get_form_link("Dynamic Item Request", result.request, true);
			frappe.show_alert({
				message: __("Brand Item request") + " " + request_link + " " + __("is pending approval. Add it to this order after it is approved."),
				indicator: "orange",
			}, 10);
		},
		error: () => {
			dialog.__srv_create_in_progress = false;
			dialog.get_primary_btn().prop("disabled", false);
		},
	});
}

function register_create_brand_item_shortcut(frm) {
	if (frm.__srv_create_brand_item_shortcut_registered) return;
	frm.__srv_create_brand_item_shortcut_registered = true;
	$(document).on("keydown.srv_create_brand_item", (event) => {
		if (
			window.cur_frm !== frm ||
			event.defaultPrevented ||
			!event.altKey ||
			event.ctrlKey ||
			event.metaKey ||
			event.shiftKey ||
			event.code !== "Digit3"
		) {
			return;
		}
		if (window.cur_dialog) return;
		event.preventDefault();
		event.stopImmediatePropagation();
		open_create_brand_item_dialog(frm);
	});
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
		const remaining_factor = rows.reduce(
			(factor, row) =>
				factor * (1 - flt(row[sales_order_discount_percentage_field]) / 100),
			1
		);
		return Math.round((1 - remaining_factor) * 1e11) / 1e9;
	}
	return flt(frm.doc[legacy_order_discount_field]);
}

function validate_order_discount_percentage(percentage) {
	return percentage >= 0 && percentage <= 100;
}

function validate_order_discount_rows(frm) {
	const rows = frm.doc[sales_order_discount_table_field];
	if (Array.isArray(rows)) {
		return rows.every((row) =>
			validate_order_discount_percentage(flt(row[sales_order_discount_percentage_field]))
		);
	}
	return validate_order_discount_percentage(flt(frm.doc[legacy_order_discount_field]));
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
		message: __("Discount Amount (%) in each Discount row must be between 0 and 100%."),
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

function sync_erp_order_discount_fields(frm, total) {
	if (Object.prototype.hasOwnProperty.call(frm.doc, legacy_order_discount_field)) {
		frm.doc[legacy_order_discount_field] = total;
	}
	if (Object.prototype.hasOwnProperty.call(frm.doc, sales_order_discount_total_field)) {
		frm.doc[sales_order_discount_total_field] = total;
	}

	frm.doc.additional_discount_percentage = total;
	if (total > 0) {
		if (!frm.doc.apply_discount_on) {
			frm.doc.apply_discount_on = "Grand Total";
		}
	} else {
		frm.doc.discount_amount = 0;
		frm.doc.base_discount_amount = 0;
	}
}

function refresh_order_total_fields(frm) {
	if (typeof frm.refresh_fields !== "function") {
		return;
	}
	frm.refresh_fields([
		"total",
		"net_total",
		"base_total",
		"base_net_total",
		"discount_amount",
		"base_discount_amount",
		"additional_discount_percentage",
		"grand_total",
		"rounded_total",
		"base_grand_total",
		"base_rounded_total",
		"in_words",
		"base_in_words",
	]);
}

function apply_order_discount_total(frm, total, options = {}) {
	if (!validate_order_discount_percentage(total)) {
		return false;
	}

	sync_erp_order_discount_fields(frm, total);

	if (options.live_input) {
		if (frm.cscript?.calculate_discounted_totals) {
			frm.cscript.calculate_discounted_totals();
			refresh_order_total_fields(frm);
		}
		render_order_discount_breakdown(frm);
		return true;
	}

	if (Object.prototype.hasOwnProperty.call(frm.doc, sales_order_discount_total_field)) {
		frm.refresh_field(sales_order_discount_total_field);
	}
	if (frm.cscript?.calculate_taxes_and_totals) {
		const result = frm.cscript.calculate_taxes_and_totals();
		if (result && typeof result.then === "function") {
			result.then(() => render_order_discount_breakdown(frm));
		}
	}
	render_order_discount_breakdown(frm);
	return true;
}

function get_order_discount_amounts(frm, total = get_order_discount_percentage(frm)) {
	const rounded_total = frm.doc.disable_rounded_total ? null : frm.doc.rounded_total;
	const final_total = flt(
		[rounded_total, frm.doc.grand_total, frm.doc.total].find(
			(value) => value !== undefined && value !== null && value !== ""
		)
	);

	if (total <= 0) {
		return {
			amount_before_discount: final_total,
			discount_amount: 0,
			amount_after_discount: final_total,
		};
	}

	const erp_applied =
		Math.abs(flt(frm.doc.additional_discount_percentage) - total) <= 0.0001 ||
		flt(frm.doc.discount_amount) > 0;
	if (erp_applied) {
		const discount_amount = flt(frm.doc.discount_amount);
		const pre_discount_base =
			frm.doc.apply_discount_on === "Net Total"
				? flt(frm.doc.net_total) + discount_amount
				: flt(frm.doc.grand_total ?? frm.doc.total) + discount_amount;
		return {
			amount_before_discount: pre_discount_base,
			discount_amount,
			amount_after_discount: final_total,
		};
	}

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
	const grand_total = format_currency(amounts.amount_before_discount, currency);
	const discount_amount = format_currency(amounts.discount_amount, currency);
	const amount_after_discount = format_currency(amounts.amount_after_discount, currency);
	let running_amount = amounts.amount_before_discount;
	const row_html = rows.length
		? rows
				.map((row) => {
					const name = frappe.utils.escape_html(row.discount_name || __("Discount"));
					const pct = flt(row[sales_order_discount_percentage_field]);
					const step_discount = running_amount * (pct / 100);
					running_amount = Math.max(running_amount - step_discount, 0);
					return `<div class="d-flex justify-content-between py-1">
						<span>${name} (${flt(pct, 2).toFixed(2)}%)</span><span>- ${format_currency(step_discount, currency)}</span>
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
				<span>${__("Effective Cascading Discount")}</span><span>${flt(total, 2).toFixed(2)}%</span>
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
	if (!validate_order_discount_rows(frm)) {
		show_order_discount_validation_error(frm);
		return false;
	}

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

				if (!validate_order_discount_percentage(percentage) || !validate_order_discount_rows(frm)) {
					show_order_discount_validation_error(frm);
					return;
				}

				const total = get_order_discount_percentage(frm);
				apply_order_discount_total(frm, total, { live_input: true });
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

function user_has_sales_order_submitter_role() {
	const submitter_role = sales_order_item_approval_boot().submitter_role;
	return Boolean(submitter_role && frappe.user.has_role(submitter_role));
}

function user_is_sales_order_admin() {
	return frappe.session.user === "Administrator" || frappe.user.has_role("System Manager");
}

function user_cannot_self_approve(frm) {
	const boot = sales_order_item_approval_boot();
	if (boot.allow_self_approval) {
		return false;
	}
	return frm.doc.owner === frappe.session.user && frappe.session.user !== "Administrator";
}

const customer_approved_order_count_field = "custom_customer_approved_order_count";

function get_customer_approved_order_state(frm) {
	const cached = frm.__srv_customer_approved_status;
	if (cached && cached.customer === frm.doc.customer) {
		return cached;
	}
	return {
		customer: frm.doc.customer,
		count: cint(frm.doc[customer_approved_order_count_field]),
		orders: [],
	};
}

function build_approved_order_links_html(orders) {
	if (!Array.isArray(orders) || !orders.length) {
		return "";
	}
	return orders
		.map((order) => {
			const name = frappe.utils.escape_html(order.name);
			const href = `/app/sales-order/${encodeURIComponent(order.name)}`;
			return `<a class="btn btn-xs btn-default ml-2" href="${href}">${name}</a>`;
		})
		.join("");
}

function render_customer_approved_order_alert(frm, { toast = false } = {}) {
	if (!frm?.doc || frm.doc.docstatus !== 0 || !frm.doc.customer) {
		return false;
	}

	const state = get_customer_approved_order_state(frm);
	const count = cint(state.count);
	if (count <= 0) {
		return false;
	}

	const can_approve = user_is_sales_order_admin();
	const customer_name = frappe.utils.escape_html(frm.doc.customer_name || frm.doc.customer);
	const links_html = build_approved_order_links_html(state.orders);
	let message;
	let color;

	if (count >= 2) {
		message = __(
			"Cannot create more than 2 approved Sales Orders for {0}.",
			[customer_name]
		);
		color = "red";
	} else if (can_approve) {
		message = __("An approved order already exists for {0}.", [customer_name]);
		color = "orange";
	} else {
		message = __("A user with the {0} role is required to submit another order.", [
			sales_order_item_approval_boot().submitter_role,
		]);
		color = "orange";
	}

	const full_html = `${message}${links_html ? ` ${links_html}` : ""}`;
	frm.dashboard?.clear_headline?.();
	frm.dashboard?.set_headline_alert?.(full_html, color, true);
	frm.__srv_customer_approved_headline_shown = true;

	const alert_key = `${frm.doc.customer}:${count}`;
	if (toast && frm.__srv_alerted_approved_customer !== alert_key) {
		frm.__srv_alerted_approved_customer = alert_key;
		frappe.show_alert?.({ message: full_html, indicator: color }, 8);
	}

	return true;
}

async function refresh_customer_approved_order_status(frm, { toast = false } = {}) {
	if (!frm?.doc || frm.doc.docstatus !== 0) {
		return;
	}

	const customer = frm.doc.customer;
	const request_id = (frm.__srv_customer_approved_req_id =
		(frm.__srv_customer_approved_req_id || 0) + 1);

	if (!customer) {
		frm.__srv_customer_approved_status = null;
		frm.__srv_alerted_approved_customer = null;
		frm.doc[customer_approved_order_count_field] = 0;
		if (frm.__srv_customer_approved_headline_shown) {
			frm.dashboard?.clear_headline?.();
			frm.__srv_customer_approved_headline_shown = false;
		}
		refresh_sales_order_item_approval_indicator(frm);
		return;
	}

	let response;
	try {
		response = await frappe.call({
			method: "srv_erp.selling.sales_order_item_approval.get_customer_approved_order_status",
			args: {
				customer,
				order_name: frm.is_new() ? null : frm.doc.name,
			},
		});
	} catch (_) {
		refresh_sales_order_item_approval_indicator(frm);
		return;
	}

	if (
		request_id !== frm.__srv_customer_approved_req_id ||
		frm.doc.docstatus !== 0 ||
		frm.doc.customer !== customer
	) {
		return;
	}

	const payload = response?.message || { count: 0, orders: [] };
	const count = cint(payload.count);
	frm.__srv_customer_approved_status = {
		customer,
		count,
		orders: Array.isArray(payload.orders) ? payload.orders : [],
	};
	frm.doc[customer_approved_order_count_field] = count;

	if (Number(frm.doc.custom_order_sent_for_review) === 1) {
		frm.states?.refresh?.();
	}

	if (count > 0) {
		render_customer_approved_order_alert(frm, { toast });
		return;
	}

	if (frm.__srv_customer_approved_headline_shown) {
		frm.dashboard?.clear_headline?.();
		frm.__srv_customer_approved_headline_shown = false;
	}
	refresh_sales_order_item_approval_indicator(frm);
}

function refresh_sales_order_item_approval_indicator(frm) {
	if (frm.doc.docstatus !== 0) {
		return;
	}
	if (render_customer_approved_order_alert(frm)) {
		return;
	}
	// Draft preparation and autosaves stay quiet. Show approval guidance once
	// the user has explicitly sent the saved order for review.
	if (!frm.doc.custom_order_sent_for_review)
		return;

	frm.dashboard?.clear_headline?.();

	const items = get_items_requiring_approval(frm);
	const required = items.length > 0;
	const is_pending = frm.doc.workflow_state === "Pending";
	const is_rejected = frm.doc.workflow_state === "Rejected";
	if (is_pending && frm.doc.brand_filter === "SRV" && !user_has_sales_order_submitter_role()) {
		const submitter_role = sales_order_item_approval_boot().submitter_role;
		frm.dashboard.set_headline_alert(
			__("Only users with the {0} role can submit SRV Sales Orders.", [submitter_role]),
			"orange", true
		);
		return;
	}
	if (is_pending && frm.doc.brand_filter !== "SRV" && !user_is_sales_order_admin()) {
		frm.dashboard.set_headline_alert(
			__("This non-SRV Sales Order is waiting for Administrator review."),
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
		setup_sales_order_brand_filter(frm);
	},
	onload(frm) {
		frm.__srv_hide_fully_delivered_items = false;
		setup_delivery_item_filter(frm);
		setup_sales_order_brand_filter(frm);
		toggle_sales_order_brand_filter_lock(frm);
	},
	onload_post_render(frm) {
		// Run after the legacy selling controller has installed its default queries.
		frappe.after_ajax(() => {
			setup_sales_order_brand_filter(frm);
			toggle_sales_order_brand_filter_lock(frm);
		});
	},
	refresh(frm) {
		add_create_brand_item_button(frm);
		register_create_brand_item_shortcut(frm);
		setup_sales_order_productivity_actions(frm);
		refresh_closed_sales_order_indicator(frm);
		refresh_sales_order_delivery_indicator(frm);
		refresh_current_stock(frm);
		setup_delivery_item_filter(frm);
		setup_sales_order_brand_filter(frm);
		toggle_sales_order_brand_filter_lock(frm);
		refresh_sales_order_items_grid(frm);
		add_delivery_item_filter_button(frm);
		setup_order_discount_input_commit(frm);
		hide_standard_sales_order_totals(frm);
		render_order_discount_breakdown(frm);
		if (!frm.doc.customer) {
			refresh_sales_order_item_approval_indicator(frm);
		}
		void refresh_customer_approved_order_status(frm);
	},
	srv_order_review_ready(frm) {
		void refresh_customer_approved_order_status(frm);
	},

	customer(frm) {
		void refresh_customer_approved_order_status(frm, { toast: true });
	},

	company(frm) {
		schedule_current_stock_refresh(frm);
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

	validate(frm) {
		if (Array.isArray(frm.doc[sales_order_discount_table_field])) {
			if (!sync_order_discount_table(frm)) {
				frappe.validated = false;
			}
		}
	},
});

frappe.ui.form.on("Sales Order Discount Detail", {
	discount_name(frm) {
		render_order_discount_breakdown(frm);
	},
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
		toggle_sales_order_brand_filter_lock(frm);
	},

	async item_code(frm, cdt, cdn) {
		toggle_sales_order_brand_filter_lock(frm);
		await validate_item_varient_brand(frm, cdt, cdn);
		toggle_sales_order_brand_filter_lock(frm);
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
		validate_discount_percentage(cdt, cdn, sales_order_rate_discount_field, "Discount (%) on Rate");
		apply_rate_discount(frm, cdt, cdn);
	},

	srv_sale_discount_percentage(frm, cdt, cdn) {
		validate_discount_percentage(cdt, cdn, sales_order_sale_discount_field, "Sale Discount (%)");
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

	items_remove(frm) {
		toggle_sales_order_brand_filter_lock(frm);
		setTimeout(() => {
			toggle_sales_order_brand_filter_lock(frm);
			render_order_discount_breakdown(frm);
		}, 0);
	},

	delivered_qty: refresh_pending_qty,
});
