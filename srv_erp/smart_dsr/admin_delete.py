"""Delete a draft duty as one transaction, preserving its audit and evidence."""

import frappe

from .admin_permissions import require_duty_override

LINKED_TYPES = (
	"DSR Dealer Photo Evidence",
	"DSR Collection",
	"DSR Night Stay",
	"DSR Break",
	"DSR Travel Leg",
	"DSR Dealer Activity",
	"DSR Expense Record",
	"DSR GPS Point",
	"DSR Tracking Event",
	"DSR Cash Ledger",
)


def delete(doc, report, why, request_key):
	from srv_erp.overdues import reverse_collection_receipt

	from . import admin

	require_duty_override()
	rows = [
		frappe.get_doc(dt, name, for_update=True)
		for dt in LINKED_TYPES
		for name in frappe.get_all(dt, filters={"duty": doc.name}, pluck="name", limit_page_length=0)
	]
	for row in rows:
		if row.get("account") and row.account != doc.account:
			frappe.throw("A linked record belongs to another User. Correct its account before deleting.")
		if row.doctype == "DSR Collection" and row.get("payment_entry"):
			state = frappe.db.get_value("Payment Entry", row.payment_entry, "docstatus", for_update=True)
			if state != 2:
				frappe.throw("Cancel Payment Entry " + row.payment_entry + " before deleting this duty.")
	all_rows = rows + ([report] if report else []) + [doc]
	snapshot = {
		"duty": doc.as_dict(),
		"linked_records": [row.as_dict() for row in rows],
		"dsr": report.as_dict() if report else None,
	}
	visits = [row.name for row in rows if row.doctype == "DSR Dealer Activity"]
	orders = []
	if visits and frappe.db.has_column("Sales Order", "custom_dsr_visit"):
		orders = frappe.get_all(
			"Sales Order",
			filters={"custom_dsr_visit": ["in", visits]},
			fields=["name", "custom_dsr_visit"],
			limit_page_length=0,
		)
	snapshot["preserved_sales_orders"] = orders
	result = admin.audit(
		"Delete duty and linked records",
		doc,
		snapshot,
		{"deleted": True, "linked_records_deleted": len(rows)},
		why,
		request_key,
	)
	# Undo manual overdue allocations and retain the independent reversed receipt history.
	for row in rows:
		if row.doctype == "DSR Collection":
			reverse_collection_receipt(row)
			for receipt in frappe.get_all(
				"Dealer Overdue Receipt",
				filters={"dsr_collection": row.name},
				fields=["name", "remarks"],
				limit_page_length=0,
			):
				frappe.db.set_value(
					"Dealer Overdue Receipt",
					receipt.name,
					{
						"dsr_collection": None,
						"remarks": (
							(receipt.remarks or "")
							+ "\nDeleted DSR collection "
							+ row.name
							+ "; audit "
							+ result.name
						).strip(),
					},
				)
	# Keep ERP Sales Orders; remove only their optional backlink to a deleted visit.
	for order in orders:
		frappe.db.set_value("Sales Order", order.name, "custom_dsr_visit", None, update_modified=False)
	# Move attachments to the audit, so deletion never removes evidence blobs.
	for row in all_rows:
		for file_name in frappe.get_all(
			"File",
			filters={"attached_to_doctype": row.doctype, "attached_to_name": row.name},
			pluck="name",
			limit_page_length=0,
		):
			frappe.db.set_value(
				"File",
				file_name,
				{
					"attached_to_doctype": "DSR Admin Audit",
					"attached_to_name": result.name,
					"attached_to_field": None,
				},
			)
	# Break links only within the exact set being deleted. External link checks remain active.
	targets = {(row.doctype, row.name) for row in all_rows}
	for row in all_rows:
		changes = {
			field.fieldname: None
			for field in row.meta.fields
			if field.fieldtype == "Link" and (field.options, row.get(field.fieldname)) in targets
		}
		if changes:
			frappe.db.set_value(row.doctype, row.name, changes, update_modified=False)
	for row in all_rows:
		row.flags.smart_dsr_admin_delete = True
		row.delete(ignore_permissions=True)
	return admin.response_audit(result)
