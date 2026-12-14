"""Property setters used to keep Sales Order discount defaults predictable."""

import frappe

from .constants import CUSTOM_DISCOUNT_FIELD


def configure_order_local_discount_defaults():
	"""Make new and duplicated orders start without inherited discounts."""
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

	# A copied discounted rate must not recreate a discount after its percentage is cleared.
	make_property_setter("Sales Order Item", "rate", "no_copy", 1, "Check")
