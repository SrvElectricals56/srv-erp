"""Refresh saved Google journey estimates while duties remain active."""

import math
from datetime import timedelta

import frappe
from frappe.utils import flt, get_datetime, now_datetime

from . import api, google_routes
from .google_config import ROUTE_UPDATE_INTERVAL_MINUTES


def refresh_active_routes():
	"""Run every 12 minutes; Google quota is reserved by calculate()."""
	for name in frappe.get_all(
		"DSR Duty Session", filters={"status": "Active"}, pluck="name", limit_page_length=0
	):
		try:
			refresh_duty(name)
		except Exception:
			# One bad duty must not prevent the remaining salespeople from updating.
			frappe.log_error(title="Smart DSR background route update failed")


def refresh_duty(name, force=False):
	doc = frappe.get_doc("DSR Duty Session", name, for_update=True)
	if doc.status != "Active":
		return
	now = now_datetime()
	if (
		not force
		and doc.get("route_update_attempted_at")
		and get_datetime(doc.route_update_attempted_at)
		> now - timedelta(minutes=ROUTE_UPDATE_INTERVAL_MINUTES)
	):
		return
	# Claim the interval before any slow external call, including failures and empty routes.
	doc.db_set("route_update_attempted_at", now, update_modified=False)
	points = frappe.get_all(
		"DSR GPS Point",
		filters={
			"duty": doc.name,
			"account": doc.account,
			"captured_at": ["between", [doc.started_at, now]],
		},
		fields=["latitude", "longitude", "accuracy", "captured_at"],
		order_by="captured_at asc, name asc",
		limit_page_length=0,
	)
	if len(points) < 2:
		return
	result = google_routes.calculate(points, flt(api.settings().max_speed_kmh))
	km = result.get("total_km")
	if (
		result.get("route_status") != "ready"
		or isinstance(km, bool)
		or not isinstance(km, (int, float))
		or not math.isfinite(km)
		or km < 0
	):
		return
	# Freshness describes the newest GPS reading represented, not the scheduler run time.
	doc.db_set(
		{
			"route_live_km": km,
			"route_live_calculated_at": now,
			"route_live_through": points[-1]["captured_at"],
		},
		update_modified=False,
	)
