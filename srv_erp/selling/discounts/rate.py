"""Item-rate discount validation and application."""

import frappe
from frappe import _
from frappe.utils import flt

from .constants import (
	CUSTOM_DISCOUNT_FIELD,
	LAST_DISCOUNT_FIELD,
	RATE_BEFORE_DISCOUNT_FIELD,
)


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
	base_rate = flt(row.get(RATE_BEFORE_DISCOUNT_FIELD), rate_precision)
	last_discount_percentage = flt(row.get(LAST_DISCOUNT_FIELD))

	if discount_percentage:
		if not base_rate or (
			rate and not is_previous_discounted_rate(row, rate, base_rate, last_discount_percentage)
		):
			base_rate = rate

		if not base_rate and not rate and not last_discount_percentage:
			return False

		set_row_value(row, RATE_BEFORE_DISCOUNT_FIELD, base_rate)
		set_row_value(row, "rate", flt(base_rate * (1 - discount_percentage / 100), rate_precision))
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
	previous_discounted_rate = flt(base_rate * (1 - discount_percentage / 100), precision)
	return abs(flt(rate, precision) - previous_discounted_rate) <= 0.000001
