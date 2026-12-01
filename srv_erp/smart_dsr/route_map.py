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
