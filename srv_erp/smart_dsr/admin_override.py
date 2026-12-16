"""Administrator duty overrides: missing evidence is recorded, never invented."""

import math

import frappe
from frappe.utils import get_datetime, getdate, now_datetime

from . import api
from .admin_permissions import require_duty_override
from .admin_vehicle import HIDDEN_FIELDS, validate_selection

# Structural identity, evidence hashes and ledger totals use their dedicated services.
EDIT_FIELDS = (
	"work_date",
	"vehicle_number",
	"fuel_type",
	"start_location",
	"started_at",
	"ended_at",
	"verified_km",
	"estimated_km",
	"gps_status",
	"gps_exception",
	"fuel_rate",
	"confirmed_insurance",
	"confirmed_puc",
	"confirmed_rc",
	"confirmed_fastag",
	"documents_confirmed_at",
	"documents_confirmed_by",
	"odometer_start",
	"odometer_end",
	"odometer_distance",
	"odometer_required",
	"no_visit_duty",
	"duty_off_reason",
	"status",
	"opening_balance",
	"closing_balance",
	"fuel_reimbursement",
	"meal_allowance",
	"last_sync",
	"gps_interrupted_at",
	"manager_notified",
	"odometer_start_photo",
	"odometer_end_photo",
	"odometer_start_captured_at",
	"odometer_end_captured_at",
)


def fields(doc):
	return [
		dict(
			fieldname=f.fieldname,
			label=f.label,
			fieldtype=f.fieldtype,
			options=f.options,
			value=doc.get(f.fieldname),
		)
		for f in doc.meta.fields
		if f.fieldname in EDIT_FIELDS and f.fieldname not in HIDDEN_FIELDS
	]


def transition(doc, status, request_key, why, resolutions=None):
	from . import admin

	require_duty_override()
	before = doc.as_dict()
	if resolutions:
		from .admin_duty_resolution import apply

		apply(doc, resolutions, request_key)
	if status == "Active":
		if frappe.db.exists(
			"DSR Duty Session",
			{
				"account": doc.account,
				"status": "Active",
				"name": ["!=", doc.name],
			},
		):
			frappe.throw("This User already has an active duty. Turn that duty OFF first.")
		doc.status, doc.ended_at = "Active", None
		doc.started_at = doc.started_at or now_datetime()
		doc.gps_status, doc.gps_interrupted_at = "Interrupted", now_datetime()
		doc.no_visit_duty = 0
	else:
		doc.status, doc.ended_at, doc.gps_status = "Closed", now_datetime(), "Stopped"
	# Keep pending visits and incomplete evidence as recorded; do not manufacture completion.
	note = "Administrator duty override; missing details were not required."
	doc.gps_exception = ((doc.gps_exception or "") + "\n" + note).strip()
	api.recalculate(doc)
	api.save(doc)
	from .fuel_expenses import sync_report

	sync_report(doc)
	api.event(doc, "Duty ON" if status == "Active" else "Duty OFF", note)
	return admin.response_audit(
		admin.audit(
			"Administrator duty override",
			doc,
			before,
			doc.as_dict(),
			why,
			request_key,
		)
	)


def edit(doc, changes, why, request_key):
	from . import admin

	require_duty_override()
	if not changes or not set(changes).issubset(EDIT_FIELDS):
		frappe.throw("Select editable duty details. System identifiers are managed automatically.")
	before = {key: doc.get(key) for key in changes}
	if "vehicle_number" in changes and changes["vehicle_number"] != doc.vehicle_number:
		validate_selection(doc.account, changes["vehicle_number"])
	previous_status = doc.status
	if "status" in changes and changes["status"] not in ("Active", "Closed", "Finalized"):
		frappe.throw("Select a valid duty status.")
	for key, value in changes.items():
		field = doc.meta.get_field(key)
		if field.fieldtype in ("Float", "Currency", "Check"):
			try:
				value = float(value or 0)
				if not math.isfinite(value) or (field.fieldtype == "Check" and value not in (0, 1)):
					raise ValueError()
			except (TypeError, ValueError):
				frappe.throw("Enter a valid value for " + field.label)
			if key == "verified_km" and value < 0:
				frappe.throw("Verified KM must be zero or greater.")
		elif field.fieldtype == "Select" and value and value not in field.options.split("\n"):
			frappe.throw("Select a valid " + field.label)
		elif field.fieldtype in ("Date", "Datetime"):
			value = (
				(getdate(value) if field.fieldtype == "Date" else api.capture_time(value)) if value else None
			)
		elif not isinstance(value, str) or len(value) > 4000:
			frappe.throw("Enter text up to 4,000 characters for " + field.label)
		doc.set(key, value)
	if not doc.work_date:
		frappe.throw("Work Date is required to identify the duty.")
	if doc.started_at and doc.ended_at and get_datetime(doc.ended_at) < get_datetime(doc.started_at):
		frappe.throw("Duty ending time must be after its starting time.")
	if "status" in changes and doc.status != previous_status:
		if doc.status == "Active":
			if frappe.db.exists(
				"DSR Duty Session", {"account": doc.account, "status": "Active", "name": ["!=", doc.name]}
			):
				frappe.throw("This User already has an active duty.")
			doc.ended_at = None
			doc.started_at = doc.started_at or now_datetime()
			doc.gps_status, doc.gps_interrupted_at = "Interrupted", now_datetime()
		else:
			doc.ended_at = doc.ended_at or now_datetime()
			doc.gps_status = "Stopped"
	if doc.status in ("Closed", "Finalized") and previous_status == "Active":
		final_status = doc.status
		doc.status = "Closed"
		api.recalculate(doc)
		doc.status = final_status
	if "opening_balance" in changes:
		openings = frappe.get_all(
			"DSR Cash Ledger", filters={"duty": doc.name, "transaction_type": "Opening"}, pluck="name"
		)
		if not openings:
			api.ledger(doc, "Opening", doc.opening_balance, doc.doctype, doc.name, "opening:" + doc.name)
		for name in openings:
			opening = frappe.get_doc("DSR Cash Ledger", name, for_update=True)
			opening.amount = doc.opening_balance
			api.save(opening)
	if "closing_balance" in changes:
		delta = doc.closing_balance - api.cash_balance(doc)
		if delta:
			api.ledger(
				doc,
				"Authorized Adjustment",
				delta,
				doc.doctype,
				doc.name,
				"inline-closing:" + request_key,
				why,
			)
	if "opening_balance" in changes or "closing_balance" in changes:
		doc.closing_balance = api.cash_balance(doc)
	api.save(doc)
	if doc.dsr:
		report = frappe.get_doc("DSR", doc.dsr, for_update=True)
		report.date = doc.work_date
		report.flags.smart_dsr_write = True
		report.flags.ignore_validate_update_after_submit = True
		report.flags.ignore_mandatory = True
		report.save(ignore_permissions=True)
		if changes.get("status") == "Finalized" and report.docstatus == 0:
			report.flags.ignore_permissions = True
			report.submit()
	return admin.response_audit(
		admin.audit(
			"Administrator edited duty",
			doc,
			before,
			{key: doc.get(key) for key in changes},
			why,
			request_key,
		)
	)
