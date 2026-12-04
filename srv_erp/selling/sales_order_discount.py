import json

import frappe
from frappe import _
from frappe.utils import flt

CUSTOM_DISCOUNT_FIELD = "srv_discount_percentage"
RATE_BEFORE_DISCOUNT_FIELD = "srv_rate_before_discount"
LAST_DISCOUNT_FIELD = "srv_last_discount_percentage"
ORDER_DISCOUNT_SECTION_FIELD = "srv_discount_section"
ORDER_DISCOUNT_TABLE_FIELD = "srv_discounts"
ORDER_DISCOUNT_DETAIL_DOCTYPE = "Sales Order Discount Detail"
ORDER_DISCOUNT_PERCENTAGE_FIELD = "discount_percentage"
ORDER_DISCOUNT_TOTAL_FIELD = "srv_total_discount_percentage"
ORDER_DISCOUNT_BREAKDOWN_FIELD = "srv_discount_breakdown"
LEGACY_ORDER_DISCOUNT_FIELD = "custom_discount__as_per_list"


def validate_sales_order_discounts(doc, method=None):
	if doc.doctype != "Sales Order":
		return

	# sync_order_discount_table(doc)

	for row in doc.get("items") or []:
		validate_discount_percentage(row)

	if apply_sales_order_rate_discounts(doc):
		doc.calculate_taxes_and_totals()


def has_document_field(doc, fieldname):
	meta = getattr(doc, "meta", None)
	if meta and callable(getattr(meta, "has_field", None)) and meta.has_field(fieldname):
		return True
	try:
		return fieldname in doc
	except TypeError:
		return False

# ANMOL: Unecessary to add total discount in item table discount column
# def get_order_discount_percentage(doc):
# 	"""Return the additive percentage represented by the order discount rows."""
# 	total = 0.0
# 	for row in doc.get(ORDER_DISCOUNT_TABLE_FIELD) or []:
# 		percentage = flt(row.get(ORDER_DISCOUNT_PERCENTAGE_FIELD))
# 		if percentage < 0 or percentage > 100:
# 			frappe.throw(
# 				_("Discount row {0}: Discount Amount (%) must be between 0 and 100.").format(
# 					row.idx
# 				),
# 				frappe.ValidationError,
# 			)
# 		total += percentage

# 	if total > 100:
# 		frappe.throw(
# 			_("Total discount from all Discount rows cannot exceed 100%."),
# 			frappe.ValidationError,
# 		)
# 	return total


# def sync_order_discount_table(doc):
# 	"""Apply the Discount table total through the existing per-item rate engine."""
# 	if not has_document_field(doc, ORDER_DISCOUNT_TABLE_FIELD):
# 		return None

# 	total = get_order_discount_percentage(doc)
# 	if has_document_field(doc, LEGACY_ORDER_DISCOUNT_FIELD):
# 		set_row_value(doc, LEGACY_ORDER_DISCOUNT_FIELD, total)
# 	if has_document_field(doc, ORDER_DISCOUNT_TOTAL_FIELD):
# 		set_row_value(doc, ORDER_DISCOUNT_TOTAL_FIELD, total)

# 	for row in doc.get("items") or []:
# 		set_row_value(row, CUSTOM_DISCOUNT_FIELD, total)
# 	return total


def validate_discount_percentage(row):
	discount_percentage = flt(row.get(CUSTOM_DISCOUNT_FIELD))
	if discount_percentage < 0 or discount_percentage > 100:
		frappe.throw(
			_("Row {0}: Discount (%) on Rate must be between 0 and 100.").format(row.idx),
			frappe.ValidationError,
		)


def apply_sales_order_rate_discounts(doc):
	applied = False
	for row in doc.get("items") or []:
		applied = apply_sales_order_rate_discount(row) or applied
	return applied


def apply_sales_order_rate_discount(row):
	discount_percentage = flt(row.get(CUSTOM_DISCOUNT_FIELD))
	rate_precision = get_rate_precision(row)
	rate = flt(row.get("rate"), rate_precision)
	base_rate = flt(
		row.get(RATE_BEFORE_DISCOUNT_FIELD),
		rate_precision,
	)
	last_discount_percentage = flt(row.get(LAST_DISCOUNT_FIELD))

	if discount_percentage:
		if not base_rate or (
			rate and not is_previous_discounted_rate(row, rate, base_rate, last_discount_percentage)
		):
			base_rate = rate

		if not base_rate and not rate and not last_discount_percentage:
			return False

		set_row_value(row, RATE_BEFORE_DISCOUNT_FIELD, base_rate)
		set_row_value(
			row,
			"rate",
			flt(base_rate * (1 - discount_percentage / 100), rate_precision),
		)
		set_row_value(row, LAST_DISCOUNT_FIELD, discount_percentage)
		return True

	if (
		base_rate
		and last_discount_percentage
		and is_previous_discounted_rate(row, rate, base_rate, last_discount_percentage)
	):
		set_row_value(row, "rate", base_rate)
		set_row_value(row, RATE_BEFORE_DISCOUNT_FIELD, 0)
		set_row_value(row, LAST_DISCOUNT_FIELD, 0)
		return True

	if base_rate or last_discount_percentage:
		set_row_value(row, RATE_BEFORE_DISCOUNT_FIELD, 0)
		set_row_value(row, LAST_DISCOUNT_FIELD, 0)
		return True

	return False


def get_rate_precision(row):
	return row.precision("rate") if hasattr(row, "precision") else None


def set_row_value(row, fieldname, value):
	if callable(getattr(row, "set", None)):
		row.set(fieldname, value)
	else:
		row[fieldname] = value


def is_previous_discounted_rate(row, rate, base_rate, discount_percentage):
	if not discount_percentage:
		return False

	precision = get_rate_precision(row)
	previous_discounted_rate = flt(
		base_rate * (1 - discount_percentage / 100),
		precision,
	)
	return abs(flt(rate, precision) - previous_discounted_rate) <= 0.000001


def create_sales_order_item_rate_discount_custom_fields():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Sales Order Item": [
				{
					"columns": 1,
					"fieldname": CUSTOM_DISCOUNT_FIELD,
					"fieldtype": "Percent",
					"in_list_view": 1,
					"insert_after": "rate",
					"label": "Applied Discount (%)",
					"default": "0",
					"no_copy": 1,
					"read_only": 1,
				},
				{
					"fieldname": RATE_BEFORE_DISCOUNT_FIELD,
					"fieldtype": "Currency",
					"hidden": 1,
					"insert_after": CUSTOM_DISCOUNT_FIELD,
					"label": "Rate Before SRV Discount",
					"no_copy": 1,
				},
				{
					"fieldname": LAST_DISCOUNT_FIELD,
					"fieldtype": "Percent",
					"hidden": 1,
					"insert_after": RATE_BEFORE_DISCOUNT_FIELD,
					"label": "Last SRV Discount (%)",
					"no_copy": 1,
				},
			]
		},
		update=True,
	)


def configure_sales_order_discount_table():
	"""Add the default-open collapsible Discount table above Order Notes."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Sales Order": [
				{
					"collapsible": 1,
					"collapsible_depends_on": "eval:true",
					"fieldname": ORDER_DISCOUNT_SECTION_FIELD,
					"fieldtype": "Section Break",
					"insert_after": "items",
					"label": "Discount",
				},
				{
					"description": "Discount percentages are added together and applied to every item rate. The total cannot exceed 100%.",
					"fieldname": ORDER_DISCOUNT_TABLE_FIELD,
					"fieldtype": "Table",
					"insert_after": ORDER_DISCOUNT_SECTION_FIELD,
					"label": "Discount",
					"no_copy": 1,
					"options": ORDER_DISCOUNT_DETAIL_DOCTYPE,
				},
				{
					"default": "0",
					"fieldname": ORDER_DISCOUNT_TOTAL_FIELD,
					"fieldtype": "Percent",
					"insert_after": "column_break3",
					"label": "Total Discount (%)",
					"hidden": 1,
					"no_copy": 1,
					"precision": "2",
					"read_only": 1,
				},
				{
					"fieldname": ORDER_DISCOUNT_BREAKDOWN_FIELD,
					"fieldtype": "HTML",
					"insert_after": ORDER_DISCOUNT_TOTAL_FIELD,
					"label": "Discount Breakdown",
					"no_copy": 1,
				},
			]
		},
		update=True,
	)

	# Keep the legacy value as a compatibility bridge for existing integrations,
	# but remove its old input from Currency and Price List.
	legacy_field = frappe.db.exists(
		"Custom Field",
		{"dt": "Sales Order", "fieldname": LEGACY_ORDER_DISCOUNT_FIELD},
	)
	if legacy_field:
		frappe.db.set_value(
			"Custom Field",
			legacy_field,
			{"hidden": 1, "reqd": 0},
			update_modified=False,
		)

	frappe.clear_cache(doctype="Sales Order")
	frappe.clear_cache(doctype=ORDER_DISCOUNT_DETAIL_DOCTYPE)


def migrate_legacy_order_discounts():
	"""Preserve saved legacy percentages as one row in the new child table."""
	if not frappe.db.exists("DocType", ORDER_DISCOUNT_DETAIL_DOCTYPE):
		return
	if not frappe.get_meta("Sales Order").has_field(LEGACY_ORDER_DISCOUNT_FIELD):
		return

	orders = frappe.get_all(
		"Sales Order",
		filters=[[LEGACY_ORDER_DISCOUNT_FIELD, ">", 0]],
		fields=["name", LEGACY_ORDER_DISCOUNT_FIELD],
	)
	for order in orders:
		if frappe.get_meta("Sales Order").has_field(ORDER_DISCOUNT_TOTAL_FIELD):
			frappe.db.set_value(
				"Sales Order",
				order.name,
				ORDER_DISCOUNT_TOTAL_FIELD,
				flt(order.get(LEGACY_ORDER_DISCOUNT_FIELD)),
				update_modified=False,
			)
		if frappe.db.exists(
			ORDER_DISCOUNT_DETAIL_DOCTYPE,
			{
				"parent": order.name,
				"parentfield": ORDER_DISCOUNT_TABLE_FIELD,
				"parenttype": "Sales Order",
			},
		):
			continue

		frappe.get_doc(
			{
				"doctype": ORDER_DISCOUNT_DETAIL_DOCTYPE,
				"parent": order.name,
				"parentfield": ORDER_DISCOUNT_TABLE_FIELD,
				"parenttype": "Sales Order",
				"idx": 1,
				"discount_name": _("Existing Discount"),
				ORDER_DISCOUNT_PERCENTAGE_FIELD: flt(order.get(LEGACY_ORDER_DISCOUNT_FIELD)),
				"description": _("Migrated from Discount (%) As Per List."),
			}
		).db_insert()


def delete_property_setter(doctype, fieldname, property_name):
	property_setter = frappe.db.exists(
		"Property Setter",
		{
			"doc_type": doctype,
			"field_name": fieldname,
			"property": property_name,
		},
	)
	if property_setter:
		frappe.delete_doc("Property Setter", property_setter, ignore_permissions=True)


def clear_standard_discount_grid_overrides():
	for fieldname in ("discount_percentage", "discount_amount"):
		for property_name in ("columns", "in_list_view"):
			delete_property_setter("Sales Order Item", fieldname, property_name)


def merge_discount_into_item_grid_columns(columns):
	columns = [dict(column) for column in (columns or [])]
	if any(column.get("fieldname") == CUSTOM_DISCOUNT_FIELD for column in columns):
		return columns

	discount_column = {"fieldname": CUSTOM_DISCOUNT_FIELD, "columns": 1}
	rate_index = next(
		(index for index, column in enumerate(columns) if column.get("fieldname") == "rate"),
		len(columns) - 1,
	)
	columns.insert(rate_index + 1, discount_column)

	width = sum(max(int(column.get("columns") or 1), 1) for column in columns)
	while width > 10:
		reducible = next(
			(
				column
				for column in columns
				if column.get("fieldname") == "item_code" and int(column.get("columns") or 1) > 1
			),
			None,
		)
		if not reducible:
			reducible = next(
				(
					column
					for column in columns
					if column.get("fieldname") != CUSTOM_DISCOUNT_FIELD
					and int(column.get("columns") or 1) > 1
				),
				None,
			)
		if reducible:
			reducible["columns"] = int(reducible.get("columns") or 1) - 1
			width -= 1
			continue

		for index in range(len(columns) - 1, -1, -1):
			if columns[index].get("fieldname") != CUSTOM_DISCOUNT_FIELD:
				width -= int(columns[index].get("columns") or 1)
				columns.pop(index)
				break
		else:
			break

	return columns


def set_sales_order_item_discount_grid_template():
	from srv_erp.grid_column_templates import (
		TEMPLATES_FIELD,
		clear_grid_column_template_boot_cache,
		get_grid_column_templates,
	)

	templates = get_grid_column_templates()
	parent_templates = templates.setdefault("Sales Order", {})
	current_columns = parent_templates.get("Sales Order Item") or [
		{"fieldname": "item_code", "columns": 2},
		{"fieldname": "qty", "columns": 1},
		{"fieldname": "uom", "columns": 1},
		{"fieldname": "stock_qty", "columns": 1},
		{"fieldname": "rate", "columns": 1},
		{"fieldname": "stock_uom_rate", "columns": 1},
	]
	meta = frappe.get_meta("Sales Order Item")
	current_columns = [
		column for column in current_columns if meta.has_field(column.get("fieldname"))
	]
	parent_templates["Sales Order Item"] = merge_discount_into_item_grid_columns(current_columns)
	frappe.db.set_single_value(
		"SRV Settings",
		TEMPLATES_FIELD,
		json.dumps(templates, separators=(",", ":"), sort_keys=True),
	)
	clear_grid_column_template_boot_cache()


def set_sales_order_item_discount_grid_columns():
	create_sales_order_item_rate_discount_custom_fields()
	clear_standard_discount_grid_overrides()
	set_sales_order_item_discount_grid_template()

	field_properties = {
		"item_code": {"columns": 2, "in_list_view": 1},
		CUSTOM_DISCOUNT_FIELD: {"columns": 1, "in_list_view": 1},
	}

	for fieldname, properties in field_properties.items():
		for property_name, value in properties.items():
			frappe.make_property_setter(
				{
					"doctype": "Sales Order Item",
					"doctype_or_field": "DocField",
					"fieldname": fieldname,
					"property": property_name,
					"value": value,
					"property_type": "Int",
				}
			)


def migrate_existing_rate_discounts():
	create_sales_order_item_rate_discount_custom_fields()
	clear_standard_discount_grid_overrides()


def configure_order_local_discount_defaults():
	"""New and duplicated orders start without discounts; saved orders are untouched."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	fields = {
		"Sales Order": (
			"custom_discount__as_per_list",
			"additional_discount_percentage",
			"discount_amount",
		),
		"Sales Order Item": ("discount_percentage", "discount_amount", CUSTOM_DISCOUNT_FIELD),
	}
	for doctype, fieldnames in fields.items():
		for fieldname in fieldnames:
			if not frappe.get_meta(doctype).has_field(fieldname):
				continue
			make_property_setter(doctype, fieldname, "default", "0", "Text")
			make_property_setter(doctype, fieldname, "no_copy", 1, "Check")
	# A copied discounted rate would recreate the discount even if its percentage
	# was cleared. Let ERPNext rebuild it from the copied price list rate instead.
	make_property_setter("Sales Order Item", "rate", "no_copy", 1, "Check")
