"""Sales Order validation entry point for the discount feature."""

from frappe.utils import flt

from .constants import (
	ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD,
	ERP_APPLY_DISCOUNT_ON_FIELD,
	ERP_DISCOUNT_AMOUNT_FIELD,
)
from .order_table import sync_order_discount_table
from .rate import apply_sales_order_rate_discounts, validate_discount_percentage


def validate_sales_order_discounts(doc, method=None):
	if doc.doctype != "Sales Order":
		return

	prev_additional = flt(doc.get(ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD))
	prev_discount_amount = flt(doc.get(ERP_DISCOUNT_AMOUNT_FIELD))
	prev_apply_on = doc.get(ERP_APPLY_DISCOUNT_ON_FIELD)

	effective_discount = sync_order_discount_table(doc)
	for row in doc.get("items") or []:
		validate_discount_percentage(row)

	rate_changed = apply_sales_order_rate_discounts(doc)
	order_discount_changed = effective_discount is not None and (
		abs(flt(doc.get(ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD)) - prev_additional) > 1e-9
		or abs(flt(doc.get(ERP_DISCOUNT_AMOUNT_FIELD)) - prev_discount_amount) > 1e-9
		or doc.get(ERP_APPLY_DISCOUNT_ON_FIELD) != prev_apply_on
		or (
			effective_discount > 0
			and not prev_discount_amount
			and flt(doc.get("grand_total") or doc.get("total")) > 0
		)
	)

	if rate_changed or order_discount_changed:
		doc.calculate_taxes_and_totals()
