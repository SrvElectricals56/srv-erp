"""Settle Google journey KM once at Duty OFF, under the existing User/duty locks."""

import math
import secrets

import frappe
from frappe.utils import flt, get_datetime

from . import api, google_routes
from .policy import money


def settle(doc):
	"""Failure rolls back closure; retries/finalization never deduct the same fuel twice.

	Store only the financial distance/source snapshot, never Google route geometry.
	Reclosing a reopened draft adjusts its single expense and posts only the difference.
	"""
	if doc.status != "Closed" or doc.get("no_visit_duty"):
		return
	fresh = doc.get("fuel_calculated_at") and get_datetime(doc.fuel_calculated_at) == get_datetime(
		doc.ended_at
	)
	if not fresh:
		points = frappe.get_all(
			"DSR GPS Point",
			filters={
				"duty": doc.name,
				"account": doc.account,
				"captured_at": ["between", [doc.started_at, doc.ended_at]],
			},
			fields=["latitude", "longitude", "accuracy", "captured_at"],
			order_by="captured_at asc, name asc",
			limit_page_length=0,
		)
		result = google_routes.calculate(points, flt(api.settings().max_speed_kmh))
		km = result.get("total_km")
		if (
			result.get("route_status") != "ready"
			or isinstance(km, bool)
			or not isinstance(km, (int, float))
			or not math.isfinite(km)
			or km < 0
		):
			frappe.throw(
				"Duty OFF could not calculate the complete Google journey for fuel. "
				+ result.get("route_message", "Retry when routing is available.")
			)
		doc.fuel_distance_km = km
		doc.fuel_distance_source = "Google road estimate"
		doc.fuel_calculated_at = doc.ended_at
	value = float(money(flt(doc.fuel_distance_km) * flt(doc.fuel_rate)))
	if not math.isfinite(value) or value < 0:
		frappe.throw("The fuel reimbursement rate must be zero or greater.")
	remarks = (
		f"Duty OFF fuel: {doc.fuel_distance_km:.4f} journey KM x {flt(doc.fuel_rate):.2f} per KM. "
		"Google estimated road distance through recorded GPS locations."
	)
	request_key = "duty-off-fuel:" + doc.name
	expense = api.repeated("DSR Expense Record", request_key, doc.account)
	previous = 0
	if expense:
		if (
			expense.duty != doc.name
			or expense.account != doc.account
			or expense.category != "Fuel Reimbursement"
			or not expense.paid_from_cash
			or expense.posting_status == "Reversed"
		):
			frappe.throw("The fuel expense was reversed or changed. Ask Administrator to review it.")
		previous = flt(expense.amount)
		expense.amount, expense.remarks = value, remarks
		expense.recorded_at = doc.ended_at
		api.save(expense)
	else:
		expense = api.insert(
			"DSR Expense Record",
			account=doc.account,
			duty=doc.name,
			category="Fuel Reimbursement",
			amount=value,
			paid_from_cash=1,
			recorded_at=doc.ended_at,
			remarks=remarks,
			request_key=api.key(request_key, doc.account),
		)
	doc.fuel_expense = expense.name
	if money(value) != money(previous):
		api.ledger(
			doc,
			"Cash Expense",
			float(money(previous) - money(value)),
			expense.doctype,
			expense.name,
			"fuel-settlement:" + secrets.token_hex(16),
			remarks,
		)
	doc.fuel_reimbursement = value


def sync_report(doc):
	"""Keep a linked draft DSR in step with the saved duty's financial settlement."""
	if doc.status != "Closed" or not doc.get("dsr") or not doc.get("fuel_calculated_at"):
		return
	report = frappe.get_doc("DSR", doc.dsr)
	if report.docstatus == 0:
		report.flags.smart_dsr_write = True
		report.flags.ignore_mandatory = True
		report.save(ignore_permissions=True)
