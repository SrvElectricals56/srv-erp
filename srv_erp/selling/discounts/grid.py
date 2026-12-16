"""Sales Order Item grid setup for the applied discount column."""

import json

import frappe

from .constants import CUSTOM_DISCOUNT_FIELD, LAST_SALE_DISCOUNT_FIELD, SALE_DISCOUNT_FIELD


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
					"columns": 1,
					"fieldname": SALE_DISCOUNT_FIELD,
					"fieldtype": "Percent",
					"in_list_view": 1,
					"insert_after": CUSTOM_DISCOUNT_FIELD,
					"label": "Sale Discount (%)",
					"default": "0",
					"no_copy": 1,
					"read_only": 0,
				},
				{
					"fieldname": "srv_rate_before_discount",
					"fieldtype": "Currency",
					"hidden": 1,
					"insert_after": SALE_DISCOUNT_FIELD,
					"label": "Rate Before SRV Discount",
					"no_copy": 1,
				},
				{
					"fieldname": "srv_last_discount_percentage",
					"fieldtype": "Percent",
					"hidden": 1,
					"insert_after": "srv_rate_before_discount",
					"label": "Last SRV Discount (%)",
					"no_copy": 1,
				},
				{
					"fieldname": LAST_SALE_DISCOUNT_FIELD,
					"fieldtype": "Percent",
					"hidden": 1,
					"insert_after": "srv_last_discount_percentage",
					"label": "Last Sale Discount (%)",
					"no_copy": 1,
				},
			]
		},
		update=True,
	)


def delete_property_setter(doctype, fieldname, property_name):
	property_setter = frappe.db.exists(
		"Property Setter",
		{"doc_type": doctype, "field_name": fieldname, "property": property_name},
	)
	if property_setter:
		frappe.delete_doc("Property Setter", property_setter, ignore_permissions=True)


def clear_standard_discount_grid_overrides():
	for fieldname in ("discount_percentage", "discount_amount"):
		for property_name in ("columns", "in_list_view"):
			delete_property_setter("Sales Order Item", fieldname, property_name)


def merge_discount_into_item_grid_columns(columns):
	columns = [dict(column) for column in (columns or [])]
	required_fields = (CUSTOM_DISCOUNT_FIELD, SALE_DISCOUNT_FIELD)
	has_all_required = all(
		any(column.get("fieldname") == fieldname for column in columns)
		for fieldname in required_fields
	)
	if has_all_required:
		return columns

	if not any(column.get("fieldname") == CUSTOM_DISCOUNT_FIELD for column in columns):
		rate_index = next(
			(index for index, column in enumerate(columns) if column.get("fieldname") == "rate"),
			len(columns) - 1,
		)
		columns.insert(rate_index + 1, {"fieldname": CUSTOM_DISCOUNT_FIELD, "columns": 1})

	if not any(column.get("fieldname") == SALE_DISCOUNT_FIELD for column in columns):
		after_index = next(
			(
				index
				for index, column in enumerate(columns)
				if column.get("fieldname") == CUSTOM_DISCOUNT_FIELD
			),
			next(
				(index for index, column in enumerate(columns) if column.get("fieldname") == "rate"),
				len(columns) - 1,
			),
		)
		columns.insert(after_index + 1, {"fieldname": SALE_DISCOUNT_FIELD, "columns": 1})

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
					if column.get("fieldname") not in required_fields
					and int(column.get("columns") or 1) > 1
				),
				None,
			)
		if reducible:
			reducible["columns"] = int(reducible.get("columns") or 1) - 1
			width -= 1
			continue

		for index in range(len(columns) - 1, -1, -1):
			if columns[index].get("fieldname") not in required_fields:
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
		SALE_DISCOUNT_FIELD: {"columns": 1, "in_list_view": 1},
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
