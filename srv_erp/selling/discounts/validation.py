"""Sales Order validation entry point for the discount feature."""

import frappe

from .order_table import sync_order_discount_table
from .rate import apply_sales_order_rate_discounts, validate_discount_percentage


def validate_sales_order_discounts(doc, method=None):
	if doc.doctype != "Sales Order":
		return

	sync_order_discount_table(doc)
	for row in doc.get("items") or []:
		validate_discount_percentage(row)

	if apply_sales_order_rate_discounts(doc):
		doc.calculate_taxes_and_totals()
