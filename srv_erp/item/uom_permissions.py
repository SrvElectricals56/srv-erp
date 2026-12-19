from datetime import date, datetime, time

import frappe
from frappe.permissions import add_permission, update_permission_property


ADMIN_ROLE = "System Manager"
UOM_WRITE_PERMISSIONS = ("create", "write", "delete")


def is_uom_administrator(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def uom_permission(doc, ptype, user=None, debug=False):
	if ptype in UOM_WRITE_PERMISSIONS:
		return is_uom_administrator(user)


def item_permission(doc, ptype, user=None, debug=False):
	if ptype != "write":
		return None

	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or "Item Manager" in roles or ADMIN_ROLE not in roles:
		return None

	if not doc.get("variant_of") or not doc.name or doc.is_new():
		return False

	previous = frappe.get_doc("Item", doc.name)
	meta = frappe.get_meta("Item")
	uoms_field = meta.get_field("uoms")
	if _field_value(doc, uoms_field) == _field_value(previous, uoms_field):
		return False

	server_fields = {"modified", "modified_by", "owner", "creation"}
	for field in meta.fields:
		if field.fieldname == "uoms" or field.fieldname in server_fields:
			continue
		if _field_value(doc, field) != _field_value(previous, field):
			return False

	return True


def _field_value(doc, field):
	value = doc.get(field.fieldname)
	if field.fieldtype == "Table":
		child_fields = frappe.get_meta(field.options).fields
		return tuple(
			tuple((child.fieldname, _normalize(row.get(child.fieldname))) for child in child_fields)
			for row in value or []
		)
	return _normalize(value)


def _normalize(value):
	if isinstance(value, (date, datetime, time)):
		return value.isoformat()
	if isinstance(value, dict):
		return tuple(sorted((key, _normalize(item)) for key, item in value.items()))
	if isinstance(value, (list, tuple)):
		return tuple(_normalize(item) for item in value)
	if hasattr(value, "as_dict"):
		return _normalize(value.as_dict())
	return value


def ensure_uom_admin_permissions():
	if not frappe.db.exists("Role", ADMIN_ROLE):
		return

	for doctype, permission_types in (
		("UOM", ("read", "create", "write", "delete")),
		("Item", ("read", "write")),
	):
		permission = frappe.db.exists(
			"Custom DocPerm",
			{"parent": doctype, "role": ADMIN_ROLE, "permlevel": 0, "if_owner": 0},
		)
		if not permission:
			add_permission(doctype, ADMIN_ROLE, ptype="read")

		for permission_type in permission_types:
			update_permission_property(
				doctype,
				ADMIN_ROLE,
				0,
				permission_type,
				1,
				validate=False,
			)

		frappe.clear_cache(doctype=doctype)
