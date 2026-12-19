import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint, flt

SHOW_PENDING_QTY_SETTING = "show_pending_qty_in_sales_order"
PENDING_QTY_FIELD = "srv_pending_qty"
SHOW_CURRENT_STOCK_SETTING = "show_current_stock_in_sales_order"
CURRENT_STOCK_FIELD = "srv_current_stock"
NARRATION_FIELD = "srv_narration"
DESCRIPTION_FIELD = "srv_description"


def set_sales_order_ui_defaults():
	if frappe.db.get_single_value("SRV Settings", SHOW_PENDING_QTY_SETTING) is None:
		frappe.db.set_single_value("SRV Settings", SHOW_PENDING_QTY_SETTING, 1)
	if frappe.db.get_single_value("SRV Settings", SHOW_CURRENT_STOCK_SETTING) is None:
		frappe.db.set_single_value("SRV Settings", SHOW_CURRENT_STOCK_SETTING, 1)


def configure_sales_order_note_fields():
	"""Add user-facing narration and description boxes below the item table."""
	create_custom_fields(
		{
			"Sales Order": [
				{
					"collapsible": 1,
					"fieldname": "srv_order_notes_section",
					"fieldtype": "Section Break",
					"insert_after": "srv_discounts",
					"label": "Order Notes",
				},
				{
					"fieldname": NARRATION_FIELD,
					"fieldtype": "Small Text",
					"insert_after": "srv_order_notes_section",
					"label": "Narration",
				},
				{
					"fieldname": DESCRIPTION_FIELD,
					"fieldtype": "Text Editor",
					"insert_after": NARRATION_FIELD,
					"label": "Description",
				},
			]
		},
		update=True,
	)
	frappe.clear_cache(doctype="Sales Order")


def configure_sales_order_pending_qty_field(enabled=None):
	if enabled is None:
		enabled = frappe.db.get_single_value("SRV Settings", SHOW_PENDING_QTY_SETTING)
	enabled = cint(enabled)

	create_custom_fields(
		{
			"Sales Order Item": [
				{
					"allow_on_submit": 1,
					"columns": 1,
					"description": "Ordered quantity minus delivered quantity, with a minimum of zero.",
					"fieldname": PENDING_QTY_FIELD,
					"fieldtype": "Float",
					"hidden": 0 if enabled else 1,
					"in_list_view": enabled,
					"insert_after": "qty",
					"label": "Pending Qty",
					"no_copy": 1,
					"non_negative": 1,
					"read_only": 1,
				}
			]
		},
		update=True,
	)

	# Keep the editable grid within Frappe's ten-column width budget when the
	# Pending Qty column is enabled, without dropping any existing SRV columns.
	width = 1 if enabled else 2
	for fieldname in ("delivery_date", "rate"):
		frappe.make_property_setter(
			{
				"doctype": "Sales Order Item",
				"doctype_or_field": "DocField",
				"fieldname": fieldname,
				"property": "columns",
				"value": width,
				"property_type": "Int",
			}
		)

	frappe.clear_cache(doctype="Sales Order Item")


def sync_sales_order_current_stock_grid_template(enabled):
	from srv_erp.grid_column_templates import (
		TEMPLATES_FIELD,
		clear_grid_column_template_boot_cache,
		get_grid_column_templates,
	)

	templates = get_grid_column_templates()
	parent_templates = templates.get("Sales Order") or {}
	columns = [dict(col) for col in (parent_templates.get("Sales Order Item") or [])]
	if not columns:
		return

	if enabled:
		if not any(col.get("fieldname") == CURRENT_STOCK_FIELD for col in columns):
			qty_index = next(
				(i for i, col in enumerate(columns) if col.get("fieldname") in ("stock_qty", "qty")),
				len(columns) - 1,
			)
			columns.insert(qty_index + 1, {"fieldname": CURRENT_STOCK_FIELD, "columns": 1})
			total_width = sum(max(cint(col.get("columns") or 1), 1) for col in columns)
			while total_width > 10:
				reducible = next(
					(
						col
						for col in columns
						if col.get("fieldname") != CURRENT_STOCK_FIELD and cint(col.get("columns") or 1) > 1
					),
					None,
				)
				if reducible:
					reducible["columns"] = cint(reducible.get("columns") or 1) - 1
					total_width -= 1
					continue
				for i in range(len(columns) - 1, -1, -1):
					if columns[i].get("fieldname") != CURRENT_STOCK_FIELD:
						total_width -= max(cint(columns[i].get("columns") or 1), 1)
						columns.pop(i)
						break
				else:
					break
	else:
		columns = [col for col in columns if col.get("fieldname") != CURRENT_STOCK_FIELD]

	parent_templates["Sales Order Item"] = columns
	templates["Sales Order"] = parent_templates
	frappe.db.set_single_value(
		"SRV Settings",
		TEMPLATES_FIELD,
		json.dumps(templates, separators=(",", ":"), sort_keys=True),
	)
	clear_grid_column_template_boot_cache()


def configure_sales_order_current_stock_field(enabled=None):
	"""Create a virtual grid field, so current stock is never stored on an order item."""
	if enabled is None:
		enabled = frappe.db.get_single_value("SRV Settings", SHOW_CURRENT_STOCK_SETTING)
	enabled = cint(enabled)

	create_custom_fields(
		{
			"Sales Order Item": [
				{
					"allow_on_submit": 1,
					"columns": 1,
					"description": "Live available stock across company warehouses. Not stored in Sales Order Item.",
					"fieldname": CURRENT_STOCK_FIELD,
					"fieldtype": "Float",
					"hidden": 0 if enabled else 1,
					"in_list_view": enabled,
					"insert_after": PENDING_QTY_FIELD,
					"is_virtual": 1,
					"label": "Current Stock",
					"no_copy": 1,
					"read_only": 1,
				}
			]
		},
		update=True,
	)
	sync_sales_order_current_stock_grid_template(enabled)
	frappe.clear_cache(doctype="Sales Order Item")


@frappe.whitelist()
def get_sales_order_item_stock(rows, company=None):
	"""Return live available stock by client row name without persisting it on Sales Order Item."""
	if frappe.session.user == "Guest" or not frappe.has_permission("Sales Order", ptype="read"):
		frappe.throw("Not permitted", frappe.PermissionError)

	rows = frappe.parse_json(rows)
	if not isinstance(rows, list):
		frappe.throw("Rows must be a list.")
	if len(rows) > 500:
		frappe.throw("Current stock can be loaded for at most 500 rows at a time.")

	valid_rows = [
		row
		for row in rows
		if isinstance(row, dict) and row.get("name") and row.get("item_code")
	]
	if not valid_rows:
		return {}

	item_codes = sorted({row["item_code"] for row in valid_rows})
	bin_filters = {"item_code": ["in", item_codes]}
	if company:
		warehouses = frappe.get_all("Warehouse", filters={"company": company}, pluck="name")
		if not warehouses:
			return {row["name"]: 0.0 for row in valid_rows}
		bin_filters["warehouse"] = ["in", warehouses]

	bins = frappe.get_all(
		"Bin",
		filters=bin_filters,
		fields=["item_code", "warehouse", "actual_qty"],
	)

	stock_by_item = {}
	for bin_row in bins:
		stock_by_item[bin_row.item_code] = stock_by_item.get(bin_row.item_code, 0.0) + flt(
			bin_row.actual_qty
		)

	return {row["name"]: flt(stock_by_item.get(row["item_code"], 0.0)) for row in valid_rows}
