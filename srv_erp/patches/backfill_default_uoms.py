import frappe


def execute():
	"""Seed one default UOM per Item without overriding an existing choice."""
	for item in frappe.get_all("Item", pluck="name"):
		rows = frappe.get_all(
			"UOM Conversion Detail",
			filters={"parent": item, "parenttype": "Item"},
			fields=["name", "uom", "idx", "is_default_uom"],
			order_by="idx asc",
		)
		if not rows or any(row.is_default_uom for row in rows):
			continue

		frappe.db.set_value(
			"UOM Conversion Detail",
			rows[0].name,
			"is_default_uom",
			1,
			update_modified=False,
		)
