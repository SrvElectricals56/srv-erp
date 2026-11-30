"""Allocated vehicle numbers for the simplified administrator duty editor."""

import frappe

from . import api
from .admin_permissions import is_enabled_user, require_admin

HIDDEN_FIELDS = frozenset(
	{
		"fuel_type",
		"fuel_rate",
		"vehicle_type",
		"make",
		"model",
		"insurance_number",
		"puc_number",
		"rc_number",
		"fastag_details",
		"insurance_available",
		"puc_available",
		"rc_available",
		"fastag_available",
		"insurance_expiry",
		"puc_expiry",
		"rc_expiry",
		"confirmed_insurance",
		"confirmed_puc",
		"confirmed_rc",
		"confirmed_fastag",
		"documents_confirmed_at",
		"documents_confirmed_by",
	}
)


def options(account):
	return frappe.get_all(
		"DSR Vehicle",
		filters={"allocated_to": account, "status": "Active"},
		fields=["name", "registration_number"],
		order_by="registration_number",
		limit_page_length=0,
	)


def validate_selection(account, registration):
	if not registration:
		return
	if not frappe.db.get_value(
		"DSR Vehicle",
		{"allocated_to": account, "status": "Active", "registration_number": registration},
		"name",
		for_update=True,
	):
		frappe.throw("Select a vehicle number allocated to this salesperson.", frappe.PermissionError)


def add(account, registration_number, why, request_key, values=None):
	from . import admin

	require_admin()
	old = admin.prior(request_key)
	if old:
		return admin.response_audit(old)
	if not is_enabled_user(account):
		frappe.throw("Select an enabled salesperson.")
	admin.require_visible_account(account)
	frappe.db.sql("select name from `tabUser` where name=%s for update", account)
	old = admin.prior(request_key)
	if old:
		return admin.response_audit(old)
	if options(account):
		frappe.throw("This salesperson already has an allocated vehicle. Select it from the list.")
	try:
		registration = api.indian_vehicle_number(registration_number)
	except ValueError as error:
		frappe.throw(str(error))
	data = api.vehicle_values({**values, "registration_number": registration}) if values is not None else None
	if data:
		api.require_vehicle_documents(data)
	existing = frappe.db.get_value("DSR Vehicle", {"registration_number": registration}, "name")
	if existing:
		doc = frappe.get_doc("DSR Vehicle", existing, for_update=True)
		if doc.allocated_to and doc.allocated_to != account:
			frappe.throw("This vehicle is already allocated to another salesperson.")
		if frappe.db.exists(
			"DSR Duty Session",
			{"vehicle_number": registration, "status": "Active", "account": ["!=", account]},
		):
			frappe.throw("This vehicle is in use on another salesperson's active duty.")
		before = doc.as_dict()
		if data:
			doc.update(data)
		doc.allocated_to, doc.status = account, "Active"
		api.save(doc)
	else:
		before = {}
		doc = api.insert(
			"DSR Vehicle",
			**(data or {"registration_number": registration, "fuel_type": ""}),
			allocated_to=account,
			status="Active",
			added_by=frappe.session.user,
			created_date=frappe.utils.now_datetime(),
		)
	return admin.response_audit(
		admin.audit("Add allocated vehicle", doc, before, doc.as_dict(), why, request_key)
	)
