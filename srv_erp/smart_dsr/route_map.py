"""Build display-only route segments without joining missing or implausible GPS intervals."""

from itertools import pairwise
from math import isfinite

from frappe.utils import get_datetime

from .policy import UNVERIFIED_INTERVAL, distance


def usable_location(point):
	"""Float defaults at (0, 0) with no accuracy are not a recorded location."""
	try:
		values = [point.get("latitude"), point.get("longitude")]
		if any(
			value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip())
			for value in values
		):
			return False
		lat, lon = map(float, values)
		accuracy = float(point.get("accuracy") or 0)
		if not isfinite(accuracy) or accuracy < 0:
			return False
		return (
			isfinite(lat)
			and isfinite(lon)
			and -90 <= lat <= 90
			and -180 <= lon <= 180
			and not (lat == 0 and lon == 0 and accuracy <= 0)
		)
	except (TypeError, ValueError, OverflowError):
		return False


def route_segments(points, max_gap=300, max_speed=160, max_accuracy=50):
	segments, gaps = [], []
	for previous, current in pairwise(points):
		if not usable_location(previous) or not usable_location(current):
			endpoint = current if usable_location(current) else previous if usable_location(previous) else {}
			gaps.append(
				{
					"from": previous.get("captured_at"),
					"to": current.get("captured_at"),
					"latitude": endpoint.get("latitude"),
					"longitude": endpoint.get("longitude"),
					"reason": "Missing GPS location",
				}
			)
			continue
		seconds = (
			get_datetime(current["captured_at"]) - get_datetime(previous["captured_at"])
		).total_seconds()
		km = distance(previous, current)
		if (
			current.get("rejection_reason") == UNVERIFIED_INTERVAL
			or not 0 < seconds <= max_gap
			or km / (seconds / 3600) > max_speed
		):
			gaps.append(
				{
					"from": previous["captured_at"],
					"to": current["captured_at"],
					"latitude": current["latitude"],
					"longitude": current["longitude"],
					"reason": "Tracking gap or implausible movement",
				}
			)
			continue
		if max(previous["accuracy"], current["accuracy"]) > 1000:
			gaps.append(
				{
					"from": previous["captured_at"],
					"to": current["captured_at"],
					"latitude": current["latitude"],
					"longitude": current["longitude"],
					"reason": "Location too imprecise",
				}
			)
			continue
		kind = (
			"verified"
			if current["verified"] and max(previous["accuracy"], current["accuracy"]) <= max_accuracy
			else "approximate"
		)
		start = [previous["latitude"], previous["longitude"]]
		end = [current["latitude"], current["longitude"]]
		if (
			segments
			and segments[-1]["kind"] == kind
			and segments[-1]["coordinates"][-1] == start
			and segments[-1]["ended_at"] == previous["captured_at"]
		):
			segments[-1]["coordinates"].append(end)
			segments[-1]["ended_at"] = current["captured_at"]
		else:
			segments.append(
				{
					"kind": kind,
					"coordinates": [start, end],
					"started_at": previous["captured_at"],
					"ended_at": current["captured_at"],
				}
			)
	return segments, gaps


def route_distance_summary(doc=None):
	"""A closed duty exposes the same distance used for its fuel settlement."""
	if doc and doc.get("fuel_calculated_at"):
		return {
			"total_km": doc.get("fuel_distance_km"),
			"route_status": "ready",
			"distance_source": doc.get("fuel_distance_source"),
		}
	if doc and doc.get("status") == "Active" and doc.get("route_live_calculated_at"):
		return {
			"total_km": doc.get("route_live_km"),
			"route_status": "ready",
			"distance_source": "Google road estimate",
			"route_calculated_at": doc.get("route_live_calculated_at"),
			"route_calculated_through": doc.get("route_live_through"),
		}
	if doc and doc.get("status") == "Active":
		return {
			"total_km": 0.0,
			"route_status": "pending",
			"distance_source": "Awaiting Google road calculation",
		}
	return {
		"total_km": None,
		"route_status": "awaiting_google",
		"distance_source": None,
	}


def duty_route_data(doc):
	"""Shared payload; callers must authorize the duty before entering this function."""
	import frappe
	from frappe.utils import cint, flt, now_datetime

	from . import api

	point_filters = {
		"duty": doc.name,
		"account": doc.account,
		"captured_at": ["between", [doc.started_at, doc.ended_at or now_datetime()]],
	}
	points = frappe.get_all(
		"DSR GPS Point",
		filters=point_filters,
		fields=[
			"name",
			"latitude",
			"longitude",
			"accuracy",
			"captured_at",
			"verified",
			"rejection_reason",
			"distance_km",
		],
		order_by="captured_at asc, name asc",
		limit_page_length=0,
	)

	configuration = api.settings()
	segments, gaps = route_segments(
		points,
		cint(configuration.max_gap_seconds),
		flt(configuration.max_speed_kmh),
		flt(configuration.max_accuracy_m),
	)
	visits = frappe.get_all(
		"DSR Dealer Activity",
		filters={"duty": doc.name, "account": doc.account, "status": ["!=", "Deleted"]},
		fields=[
			"name",
			"customer",
			"latitude",
			"longitude",
			"accuracy",
			"arrived_at",
			"departed_at",
			"status",
		],
		order_by="arrived_at asc",
		limit_page_length=0,
	)
	from .google_config import ROUTE_UPDATE_INTERVAL_MINUTES, browser_api_key
	from .google_routes import calculate

	map_key = browser_api_key()
	google_result = (
		calculate(points, flt(configuration.max_speed_kmh))
		if map_key
		else {
			**route_distance_summary(),
			"segments": [],
			"route_message": "Save both Google API keys in DSR Settings.",
		}
	)
	if doc.get("fuel_calculated_at") and doc.status != "Active":
		google_result.update(route_distance_summary(doc))
	return api.public_dates(
		{
			"duty": doc.name,
			"status": doc.status,
			"account": doc.account,
			"vehicle_number": doc.vehicle_number,
			"points": points,
			"segments": segments,
			"gaps": gaps,
			"visits": visits,
			"verified_km": doc.verified_km,
			"estimated_km": doc.get("estimated_km"),
			**google_result,
			"maps_browser_key": map_key,
			"update_interval_seconds": ROUTE_UPDATE_INTERVAL_MINUTES * 60,
			"last_sync": doc.last_sync,
		}
	)
