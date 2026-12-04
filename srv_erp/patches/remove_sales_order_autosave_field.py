import frappe


def execute():
	"""Remove the retired autosave review flag from Sales Order metadata."""
	name = frappe.db.get_value(
		"Custom Field",
		{"dt": "Sales Order", "fieldname": "custom_order_sent_for_review"},
		"name",
	)
	if name:
		frappe.delete_doc("Custom Field", name, ignore_permissions=True)
	frappe.clear_cache(doctype="Sales Order")
