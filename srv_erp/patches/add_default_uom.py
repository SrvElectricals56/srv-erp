import frappe


def execute():
	fieldname = "is_default_uom"
	if frappe.db.exists("Custom Field", {"dt": "UOM Conversion Detail", "fieldname": fieldname}):
		return

	frappe.get_doc(
		{
			"doctype": "Custom Field",
			"dt": "UOM Conversion Detail",
			"label": "Default UOM",
			"fieldname": fieldname,
			"fieldtype": "Check",
			"insert_after": "conversion_factor",
			"in_list_view": 1,
			"default": 0,
			"description": "Use this UOM in Stock Balance's Default UOM column.",
		}
	).insert(ignore_permissions=True)
