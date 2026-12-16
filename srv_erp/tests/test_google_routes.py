import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import frappe
import requests

from srv_erp.smart_dsr import google_routes as routes


class TestGoogleRoutes(unittest.TestCase):
	def points(self, n=2):
		return [
			dict(
				latitude=28 + i * 0.01,
				longitude=77,
				accuracy=5,
				captured_at=datetime(2026, 12, 16, 9) + timedelta(minutes=10 * i),
				verified=1,
			)
			for i in range(n)
		]

	def response(self, legs=1, metres=1500):
		r = Mock(status_code=200, content=b"{}")
		r.json.return_value = {
			"routes": [
				{
					"distanceMeters": metres * legs,
					"legs": [{"distanceMeters": metres} for _ in range(legs)],
					"polyline": {"encodedPolyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
				}
			]
		}
		return r

	def test_two_hour_gap_uses_google_metres_not_straight_line(self):
		points = self.points()
		points[1].update(
			latitude=28.3,
			captured_at=points[0]["captured_at"] + timedelta(hours=2),
			verified=0,
			rejection_reason="Unverified interval",
		)
		with (
			patch.object(routes.google_config, "routes_api_key", return_value="test-private-key"),
			patch.object(routes, "reserve_requests", return_value=True) as reserve,
			patch.object(routes.requests, "post", return_value=self.response(metres=42000)) as post,
		):
			result = routes.calculate(points)
		self.assertEqual(result["total_km"], 42)
		self.assertEqual(result["route_status"], "ready")
		reserve.assert_called_once_with(1)
		self.assertEqual(post.call_args.kwargs["json"]["destination"]["location"]["latLng"]["latitude"], 28.3)
		self.assertNotIn("test-private-key", str(result))

	def test_chronological_waypoints_and_no_double_count_on_batch_boundary(self):
		points = self.points(24)
		parts = list(routes.chunks(points))
		self.assertEqual([len(p) for p in parts], [12, 12, 2])
		self.assertEqual(sum(len(p) - 1 for p in parts), 23)
		self.assertEqual(parts[0][-1], parts[1][0])
		with (
			patch.object(routes.google_config, "routes_api_key", return_value="test"),
			patch.object(routes, "reserve_requests", return_value=True),
			patch.object(
				routes.requests, "post", side_effect=[self.response(11), self.response(11), self.response(1)]
			) as post,
		):
			result = routes.calculate(points)
		self.assertEqual(result["total_km"], 34.5)
		body = post.call_args_list[0].kwargs["json"]
		self.assertFalse(body["optimizeWaypointOrder"])
		self.assertEqual(len(body["intermediates"]), 10)
		self.assertEqual(body["routingPreference"], "TRAFFIC_UNAWARE")

	def test_quota_blocks_all_provider_calls(self):
		with (
			patch.object(routes.google_config, "routes_api_key", return_value="test"),
			patch.object(routes, "reserve_requests", return_value=False),
			patch.object(routes.requests, "post") as post,
		):
			result = routes.calculate(self.points())
		self.assertIsNone(result["total_km"])
		self.assertEqual(result["route_status"], "quota_exceeded")
		post.assert_not_called()

	def test_failure_never_returns_partial_or_zero_distance(self):
		with (
			patch.object(routes.google_config, "routes_api_key", return_value="test"),
			patch.object(routes, "reserve_requests", return_value=True),
			patch.object(
				routes.requests, "post", side_effect=[self.response(11), requests.Timeout("test-private-key")]
			),
		):
			result = routes.calculate(self.points(13))
		self.assertIsNone(result["total_km"])
		self.assertEqual(result["segments"], [])
		self.assertNotIn("test-private-key", str(result))

	def test_missing_key_never_calls_google(self):
		with (
			patch.object(routes.google_config, "routes_api_key", return_value=""),
			patch.object(routes.requests, "post") as post,
		):
			self.assertEqual(routes.calculate(self.points())["route_status"], "awaiting_google")
		post.assert_not_called()

	def test_polyline_decode_and_malformed_geometry(self):
		self.assertEqual(
			routes.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"),
			[[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]],
		)
		with self.assertRaises(routes.RoutingUnavailable):
			routes.decode_polyline("_")

	def test_quota_uses_one_atomic_reservation_and_pacific_day(self):
		cache = Mock()
		cache.eval.return_value = 1
		with patch.object(frappe, "cache", return_value=cache):
			self.assertTrue(routes.reserve_requests(3))
		args = cache.eval.call_args.args
		self.assertEqual(args[1], 1)
		self.assertIn("srv-smart-dsr-maps", args[2])
		self.assertEqual(args[3:5], (3, 1100))

	def test_missing_endpoints_or_implausible_jump_are_unavailable_not_zero(self):
		for points in (self.points(1), [self.points()[0], {**self.points()[1], "latitude": 60}]):
			with (
				patch.object(routes.google_config, "routes_api_key", return_value="test"),
				patch.object(routes.requests, "post") as post,
			):
				result = routes.calculate(points)
			self.assertIsNone(result["total_km"])
			post.assert_not_called()
