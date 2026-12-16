import frappe


def execute():
	if not frappe.db.exists("Report", "Stock Balance"):
		return

	frappe.db.set_value(
		"Report",
		"Stock Balance",
		{"prepared_report": 1, "disable_prepared_report_automation": 0},
		update_modified=False,
	)
