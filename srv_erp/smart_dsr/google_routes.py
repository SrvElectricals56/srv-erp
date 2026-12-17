"""On-demand Google road distance; original GPS evidence is never overwritten."""

import math
import time
from datetime import datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

import frappe
import requests
from frappe.utils import get_datetime
from redis import Redis
from redis.exceptions import RedisError

from . import google_config
from .policy import distance
from .route_map import usable_location

ENDPOINT = "https://routes.googleapis.com/directions/v2:computeRoutes"
MAX_POINTS = 12  # origin + at most 10 intermediate waypoints + destination
QUOTA_SCOPE = "srv-smart-dsr-maps"


class RoutingUnavailable(Exception):
	pass


def reserve_requests(count):
	"""Atomically reserve ALL batches, before any provider call, across this Redis deployment.

	Sites/servers sharing a Google project must share this quota Redis database.
	Only quota counters are stored; Google route responses are not cached.
	"""
	day = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
	key = f"smart-dsr:google-routes:{QUOTA_SCOPE}:{day}"
	conf = getattr(frappe.local, "conf", None) or {}
	url = conf.get("google_routes_quota_redis_url")
	cache = Redis.from_url(url) if url else frappe.cache()
	return bool(
		cache.eval(
			"""local n=tonumber(redis.call('GET',KEYS[1]) or '0')
		if n+tonumber(ARGV[1])>tonumber(ARGV[2]) then return 0 end
		redis.call('INCRBY',KEYS[1],ARGV[1]);redis.call('EXPIRE',KEYS[1],ARGV[3]);return 1""",
			1,
			key,
			count,
			google_config.DAILY_ROUTE_REQUEST_LIMIT,
			172800,
		)
	)


def chunks(points, max_speed=160):
	group = []
	for previous, current in pairwise(points):
		valid = usable_location(previous) and usable_location(current)
		if valid:
			seconds = (
				get_datetime(current["captured_at"]) - get_datetime(previous["captured_at"])
			).total_seconds()
			km = distance(previous, current)
			valid = seconds > 0 and max(previous["accuracy"], current["accuracy"]) <= 1000
			valid = valid and km * 1000 > max(previous["accuracy"], current["accuracy"])
			valid = valid and km / (seconds / 3600) <= max_speed
		if not valid:
			if len(group) > 1:
				yield group
			group = []
			continue
		if not group:
			group = [previous]
		group.append(current)
		if len(group) == MAX_POINTS:
			yield group
			group = [current]
	if len(group) > 1:
		yield group


def decode_polyline(encoded):
	coordinates, index, lat, lon = [], 0, 0, 0
	if not isinstance(encoded, str) or len(encoded) > 1000000:
		raise RoutingUnavailable("Google returned invalid route geometry.")
	while index < len(encoded):
		deltas = []
		for _ in range(2):
			value = shift = 0
			while True:
				if index >= len(encoded) or shift > 30:
					raise RoutingUnavailable("Google returned invalid route geometry.")
				byte = ord(encoded[index]) - 63
				index += 1
				if not 0 <= byte <= 63:
					raise RoutingUnavailable("Google returned invalid route geometry.")
				value |= (byte & 31) << shift
				shift += 5
				if byte < 32:
					break
			deltas.append(~(value >> 1) if value & 1 else value >> 1)
		lat += deltas[0]
		lon += deltas[1]
		if abs(lat) > 9000000 or abs(lon) > 18000000:
			raise RoutingUnavailable("Google returned invalid route geometry.")
		coordinates.append([lat / 100000, lon / 100000])
	if len(coordinates) < 2:
		raise RoutingUnavailable("Google returned empty route geometry.")
	return coordinates


def metres(value):
	if (
		isinstance(value, bool)
		or not isinstance(value, (int, float))
		or not math.isfinite(value)
		or value < 0
	):
		raise RoutingUnavailable("Google returned invalid road distance.")
	return value


def request_chunk(points, key, max_speed):
	def waypoint(point):
		return {"location": {"latLng": {"latitude": point["latitude"], "longitude": point["longitude"]}}}

	response = requests.post(
		ENDPOINT,
		headers={
			"X-Goog-Api-Key": key,
			"X-Goog-FieldMask": "routes.distanceMeters,routes.legs.distanceMeters,routes.polyline.encodedPolyline",
		},
		json={
			"origin": waypoint(points[0]),
			"destination": waypoint(points[-1]),
			"intermediates": [waypoint(p) for p in points[1:-1]],
			"travelMode": "DRIVE",
			"routingPreference": "TRAFFIC_UNAWARE",
			"computeAlternativeRoutes": False,
			"optimizeWaypointOrder": False,
			"units": "METRIC",
		},
		timeout=(3, 15),
		allow_redirects=False,
	)
	if response.status_code != 200:
		raise RoutingUnavailable(
			f"Google Routes request failed (HTTP {response.status_code}). Check credentials, billing and restrictions."
		)
	if len(response.content) > 5000000:
		raise RoutingUnavailable("Google route response is too large.")
	payload = response.json()
	if not payload.get("routes"):
		raise RoutingUnavailable("Google could not find a driving route through these locations.")
	route = payload["routes"][0]
	km = metres(route["distanceMeters"]) / 1000
	legs = route.get("legs", [])
	if len(legs) != len(points) - 1:
		raise RoutingUnavailable("Google omitted intermediate route sections.")
	if abs(sum(metres(leg["distanceMeters"]) for leg in legs) / 1000 - km) > max(0.001, km * 0.001):
		raise RoutingUnavailable("Google route distances do not agree.")
	for (previous, current), leg in zip(pairwise(points), legs, strict=True):
		seconds = (
			get_datetime(current["captured_at"]) - get_datetime(previous["captured_at"])
		).total_seconds()
		if metres(leg["distanceMeters"]) / 1000 / (seconds / 3600) > max_speed:
			raise RoutingUnavailable(
				"The road distance implies implausible travel speed. Review the GPS points."
			)
	return {
		"kind": "road_estimate",
		"coordinates": decode_polyline(route["polyline"]["encodedPolyline"]),
		"distance_km": km,
		"started_at": points[0]["captured_at"],
		"ended_at": points[-1]["captured_at"],
	}


def calculate(points, max_speed=160):
	result = {
		"total_km": None,
		"route_status": "unavailable",
		"distance_source": "Google road estimate",
		"segments": [],
	}
	key = google_config.routes_api_key()
	if not key:
		return {
			**result,
			"route_status": "awaiting_google",
			"route_message": "Save the Google Routes Backend API Key in DSR Settings.",
		}
	points = [p for p in points if usable_location(p) and p["accuracy"] <= 1000]
	if len(points) < 2:
		return {
			**result,
			"route_message": "At least two usable GPS locations are needed to calculate road KM.",
		}
	for previous, current in pairwise(points):
		seconds = (
			get_datetime(current["captured_at"]) - get_datetime(previous["captured_at"])
		).total_seconds()
		if seconds <= 0 or distance(previous, current) / (seconds / 3600) > max_speed:
			return {
				**result,
				"route_message": "GPS timestamps or movement are implausible. Review the recorded locations.",
			}
	parts = list(chunks(points, max_speed))
	if not parts:
		return {
			**result,
			"total_km": 0.0,
			"route_status": "ready",
			"route_message": "No measurable movement between reliable GPS readings.",
		}
	try:
		if not reserve_requests(len(parts)):
			return {
				**result,
				"route_status": "quota_exceeded",
				"route_message": "Daily routing limit reached. GPS recording continues.",
			}
		segments = []
		deadline = time.monotonic() + 45
		for part in parts:
			if time.monotonic() >= deadline:
				raise RoutingUnavailable(
					"Road calculation timed out before the complete journey was available. Retry later."
				)
			segments.append(request_chunk(part, key, max_speed))
	except (
		requests.RequestException,
		RedisError,
		ValueError,
		KeyError,
		TypeError,
		RoutingUnavailable,
	) as exc:
		# Never return request objects, response bodies or exception details that might contain credentials.
		message = (
			str(exc)
			if isinstance(exc, RoutingUnavailable)
			else "Google road calculation failed. Retry later."
		)
		return {**result, "route_message": message}
	return {
		**result,
		"total_km": round(sum(s["distance_km"] for s in segments), 4),
		"segments": segments,
		"route_status": "ready",
		"route_message": "Estimated road distance through the recorded GPS locations.",
	}
