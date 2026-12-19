"""A dedicated, read-only role for the manual overdue register."""

import frappe

OVERDUES_ROLE = "Overdues"


def ensure_role():
	if not frappe.db.exists("Role", OVERDUES_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": OVERDUES_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def setup():
	ensure_role()
	for name in ("dealer_overdue", "dealer_overdue_receipt"):
		frappe.reload_doc("srv_erp", "doctype", name)
	frappe.reload_doc("srv_erp", "page", "overdues")


def add_access_to_boot(bootinfo):
	bootinfo.overdues_access = frappe.session.user != "Guest" and bool(
		frappe.has_permission("Dealer Overdue", "read") and frappe.get_doc("Page", "overdues").is_permitted()
	)
