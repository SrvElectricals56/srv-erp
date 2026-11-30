"""Explicit access to the salesperson Smart DSR page, separate from administration."""

import frappe

from .admin_permissions import is_admin, is_enabled_user

SMART_DSR_ROLE = "Smart DSR"
SALES_ACCESS_ROLES = frozenset({SMART_DSR_ROLE, "Sales Person", "Sales Manager"})


def can_access(user=None):
	user = user or frappe.session.user
	return is_enabled_user(user) and (
		is_admin(user) or bool(SALES_ACCESS_ROLES.intersection(frappe.get_roles(user)))
	)


def ensure_role():
	if not frappe.db.exists("Role", SMART_DSR_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": SMART_DSR_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def add_access_to_boot(bootinfo):
	bootinfo.smart_dsr_access = bool(can_access())
