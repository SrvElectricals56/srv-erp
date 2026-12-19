from types import SimpleNamespace

import frappe
from erpnext.controllers.stock_controller import StockController
from erpnext.stock.doctype.delivery_note.delivery_note import DeliveryNote
from frappe.utils import cint, flt


class DeliveryUOMMixin:
	def validate_uom_is_integer(self, uom_field, qty_fields, child_dt=None):
		if self.is_return:
			return super().validate_uom_is_integer(uom_field, qty_fields, child_dt)

		# Keep the existing behavior for other DocTypes.
		if self.doctype != "Delivery Note":
			if uom_field != "uom" or qty_fields != "qty":
				return super().validate_uom_is_integer(uom_field, qty_fields, child_dt)

			from erpnext.utilities.transaction_base import validate_uom_is_integer

			rows = [
				row
				for row in self.get_all_children(parenttype=child_dt)
				if row.get("uom") == row.get("stock_uom")
				or (self.doctype == "Sales Invoice" and not row.get("dn_detail"))
			]
			return validate_uom_is_integer(
				SimpleNamespace(get_all_children=lambda parenttype=None: rows),
				uom_field,
				qty_fields,
				child_dt,
			)

		if uom_field not in ("uom", "stock_uom"):
			return super().validate_uom_is_integer(uom_field, qty_fields, child_dt)

		# Fractional package quantities are allowed; whole-number UOM rules still apply.
		rows = self.get_all_children(parenttype=child_dt)
		if uom_field == "uom":
			rows = [row for row in rows if row.get("uom") == row.get("stock_uom")]

		qty_fields = [qty_fields] if isinstance(qty_fields, str) else qty_fields
		uoms = {row.get(uom_field) for row in rows if row.get(uom_field)}
		if not uoms:
			return

		whole_number_uoms = {
			row[0]
			for row in frappe.db.get_values(
				"UOM",
				filters={"name": ("in", list(uoms)), "must_be_whole_number": 1},
				fieldname="name",
				cache=False,
			)
		}

		for row in rows:
			if row.get(uom_field) not in whole_number_uoms:
				continue
			for fieldname in qty_fields:
				qty = row.get(fieldname)
				if qty and flt(qty, row.precision(fieldname)) != cint(qty):
					frappe.throw(
						frappe._(
							"Row {1}: Quantity ({0}) cannot be a fraction. To allow this, disable '{2}' in UOM {3}."
						).format(qty, row.idx, frappe._("Must be Whole Number"), row.get(uom_field))
					)

	def validate_rate_with_reference_doc(self, ref_details):
		for reference in ref_details:
			if reference[0] != "Sales Order":
				super().validate_rate_with_reference_doc([reference])
				continue
			originals = []
			try:
				for row in self.items:
					if not row.so_detail:
						continue
					factor = frappe.db.get_value("Sales Order Item", row.so_detail, "conversion_factor")
					originals.append((row, row.rate))
					row.rate = flt(row.rate) * flt(factor) / flt(row.conversion_factor)
				super().validate_rate_with_reference_doc([reference])
			finally:
				for row, rate in originals:
					row.rate = rate


class SRVDeliveryNote(DeliveryUOMMixin, DeliveryNote):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# ERPNext sums row qty; mixed UOM rows must be expressed in the SO line UOM.
		for rule in self.status_updater:
			if rule.get("target_dt") == "Sales Order Item":
				rule["source_field"] = (
					"stock_qty / nullif((select conversion_factor from `tabSales Order Item` where name = `tabDelivery Note Item`.so_detail), 0)"
				)
				rule["second_source_field"] = (
					"stock_qty / nullif((select conversion_factor from `tabSales Order Item` where name = `tabSales Invoice Item`.so_detail), 0)"
				)

	def validate_with_previous_doc(self):
		reference_docs = {
			"Sales Order": {
				"ref_dn_field": "against_sales_order",
				"compare_fields": [
					["customer", "="],
					["company", "="],
					["project", "="],
					["currency", "="],
				],
			},
			"Sales Order Item": {
				"ref_dn_field": "so_detail",
				"compare_fields": [],
				"is_child_table": True,
				"allow_duplicate_prev_row_id": True,
			},
			"Sales Invoice": {
				"ref_dn_field": "against_sales_invoice",
				"compare_fields": [
					["customer", "="],
					["company", "="],
					["project", "="],
					["currency", "="],
				],
			},
			"Sales Invoice Item": {
				"ref_dn_field": "si_detail",
				"compare_fields": [["item_code", "="], ["uom", "="], ["conversion_factor", "="]],
				"is_child_table": True,
				"allow_duplicate_prev_row_id": True,
			},
		}
		if self.is_return:
			return StockController.validate_with_previous_doc(self, reference_docs)
		from srv_erp.selling.delivery_note import validate_delivery_sales_order_references

		validate_delivery_sales_order_references(self)
		StockController.validate_with_previous_doc(self, reference_docs)

		if (
			cint(frappe.db.get_single_value("Selling Settings", "maintain_same_sales_rate"))
			and not self.is_return
			and not self.is_internal_customer
		):
			self.validate_rate_with_reference_doc(
				[
					["Sales Order", "against_sales_order", "so_detail"],
					["Sales Invoice", "against_sales_invoice", "si_detail"],
				]
			)
