"""Order-level discount table validation, configuration, and migration."""

import frappe
from frappe import _
from frappe.utils import flt

from .constants import (
	LEGACY_ORDER_DISCOUNT_FIELD,
	ORDER_DISCOUNT_BREAKDOWN_FIELD,
	ORDER_DISCOUNT_DETAIL_DOCTYPE,
	ORDER_DISCOUNT_PERCENTAGE_FIELD,
	ORDER_DISCOUNT_SECTION_FIELD,
	ORDER_DISCOUNT_TABLE_FIELD,
	ORDER_DISCOUNT_TOTAL_FIELD,
)


def has_document_field(doc, fieldname):
	meta = getattr(doc, "meta", None)
	if meta and callable(getattr(meta, "has_field", None)) and meta.has_field(fieldname):
		return True
	try:
		return fieldname in doc
	except TypeError:
		return False


def get_order_discount_percentage(doc):
	"""Return the additive order discount after validating every row."""
	total = 0.0
	for row in doc.get(ORDER_DISCOUNT_TABLE_FIELD) or []:
		percentage = flt(row.get(ORDER_DISCOUNT_PERCENTAGE_FIELD))
		if percentage < 0 or percentage > 100:
			frappe.throw(
				_("Discount row {0}: Discount Amount (%) must be between 0 and 100.").format(row.idx),
				frappe.ValidationError,
			)
		total += percentage

	if total > 100:
		frappe.throw(
			_("Total discount from all Discount rows cannot exceed 100%."),
			frappe.ValidationError,
		)
	return total


def sync_order_discount_table(doc):
	"""Validate and persist the calculated total without changing item rates."""
	if not has_document_field(doc, ORDER_DISCOUNT_TABLE_FIELD):
		return None

	total = get_order_discount_percentage(doc)
	if has_document_field(doc, LEGACY_ORDER_DISCOUNT_FIELD):
		_set_value(doc, LEGACY_ORDER_DISCOUNT_FIELD, total)
	if has_document_field(doc, ORDER_DISCOUNT_TOTAL_FIELD):
		_set_value(doc, ORDER_DISCOUNT_TOTAL_FIELD, total)
	return total


def configure_sales_order_discount_table():
	"""Create the default-open Discount section above Order Notes."""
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

	legacy_field = frappe.db.exists(
		"Custom Field", {"dt": "Sales Order", "fieldname": LEGACY_ORDER_DISCOUNT_FIELD}
	)
	if legacy_field:
		frappe.db.set_value(
			"Custom Field", legacy_field, {"hidden": 1, "reqd": 0}, update_modified=False
		)

	frappe.clear_cache(doctype="Sales Order")
	frappe.clear_cache(doctype=ORDER_DISCOUNT_DETAIL_DOCTYPE)


def migrate_legacy_order_discounts():
	"""Convert saved legacy percentages into one child-table row."""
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
			{"parent": order.name, "parentfield": ORDER_DISCOUNT_TABLE_FIELD, "parenttype": "Sales Order"},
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


def _set_value(doc, fieldname, value):
	if callable(getattr(doc, "set", None)):
		doc.set(fieldname, value)
	else:
		doc[fieldname] = value
