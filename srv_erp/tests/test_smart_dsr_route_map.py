"""Routes preserve gaps and enforce the existing administrator/report scope."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import admin, api
from srv_erp.smart_dsr.route_map import route_segments, usable_location


class TestRouteSegments(unittest.TestCase):
	def point(self, minutes, latitude=28, accuracy=5, verified=1):
		return dict(
			latitude=latitude,
			longitude=77,
			accuracy=accuracy,
			verified=verified,
			captured_at=datetime(2026, 11, 17, 9) + timedelta(minutes=minutes),
		)

	def test_merges_continuous_verified_segments(self):
		segments, gaps = route_segments([self.point(0), self.point(1, 28.001), self.point(2, 28.002)])
		self.assertEqual(len(segments), 1)
		self.assertEqual(segments[0]["kind"], "verified")
		self.assertEqual(len(segments[0]["coordinates"]), 3)
		self.assertEqual(gaps, [])

	def test_coarse_readings_are_approximate(self):
		segments, gaps = route_segments([self.point(0), self.point(1, 28.001, 200, 0)])
		self.assertEqual(segments[0]["kind"], "approximate")
		self.assertEqual(gaps, [])

	def test_missing_time_implausible_speed_and_very_poor_accuracy_are_not_connected(self):
		for current in (
			self.point(10, 28.001),
			self.point(1, 40),
			self.point(1, 28.001, 5000, 0),
			self.point(0),
		):
			with self.subTest(current=current):
				segments, gaps = route_segments([self.point(0), current])
				self.assertEqual(segments, [])
				self.assertEqual(len(gaps), 1)

	def test_route_does_not_bridge_across_gap(self):
		segments, gaps = route_segments(
			[self.point(0), self.point(1, 28.001), self.point(10, 28.002), self.point(11, 28.003)]
		)
		self.assertEqual(len(segments), 2)
		self.assertEqual(len(gaps), 1)

	def test_short_reported_interruption_is_a_gap_before_a_verified_segment(self):
		first = self.point(0)
		recovery = dict(self.point(1, 28.001, verified=0), rejection_reason="Unverified interval")
		last = self.point(2, 28.002)
		segments, gaps = route_segments([first, recovery, last])
		self.assertEqual([segment["kind"] for segment in segments], ["verified"])
		self.assertEqual(segments[0]["started_at"], recovery["captured_at"])
		self.assertEqual(len(gaps), 1)
		self.assertEqual((gaps[0]["from"], gaps[0]["to"]), (first["captured_at"], recovery["captured_at"]))

	def test_empty_and_single_point_routes(self):
		self.assertEqual(route_segments([]), ([], []))
		self.assertEqual(route_segments([self.point(0)]), ([], []))

	def test_missing_default_location_is_not_a_route_point_or_a_bridge(self):
		missing = dict(self.point(1), latitude=0, longitude=0, accuracy=0)
		segments, gaps = route_segments([self.point(0), missing, self.point(2, 28.002)])
		self.assertEqual(segments, [])
		self.assertEqual(len(gaps), 2)
		self.assertTrue(all(gap["latitude"] != 0 for gap in gaps))

	def test_missing_blank_and_out_of_range_coordinates_are_not_usable(self):
		for point in (
			{"latitude": None, "longitude": 77},
			{"latitude": "", "longitude": 77},
			{"latitude": 91, "longitude": 77},
			{"latitude": 28, "longitude": float("nan")},
			{"latitude": 0, "longitude": 0, "accuracy": 0},
		):
			with self.subTest(point=point):
				self.assertFalse(usable_location(point))

	def test_real_zero_axis_coordinates_are_preserved(self):
		for lat, lon in [(0, 77), (28, 0), (0, 0)]:
			self.assertTrue(usable_location({"latitude": lat, "longitude": lon, "accuracy": 5}))


class TestRouteAccess(unittest.TestCase):
	def setUp(self):
		stub = patch.object(frappe, "local", frappe._dict(flags=frappe._dict(in_test=False)))
		stub.start()
		self.addCleanup(stub.stop)
		keys = patch("srv_erp.smart_dsr.google_config.browser_api_key", return_value="")
		keys.start()
		self.addCleanup(keys.stop)

	def test_non_admin_is_rejected_before_reading_gps(self):
		with (
			patch.object(admin, "require_admin", side_effect=frappe.PermissionError),
			patch.object(frappe, "get_all") as query,
		):
			with self.assertRaises(frappe.PermissionError):
				admin.duty_route("duty")
			query.assert_not_called()

	def test_salesperson_route_enforces_ownership_before_reading_points(self):
		with (
			patch.object(api, "duty_doc", side_effect=frappe.PermissionError),
			patch.object(frappe, "get_all") as query,
		):
			with self.assertRaises(frappe.PermissionError):
				api.duty_route.__wrapped__("other-duty")
			query.assert_not_called()

	def test_salesperson_route_uses_the_shared_preparation_payload(self):
		doc = frappe._dict(name="own-duty", account="sales")
		with (
			patch.object(api, "duty_doc", return_value=doc) as authorize,
			patch(
				"srv_erp.smart_dsr.route_map.duty_route_data",
				return_value={"total_km": None, "route_status": "awaiting_google"},
			) as build,
		):
			result = api.duty_route.__wrapped__("own-duty")
			authorize.assert_called_once_with("own-duty")
			build.assert_called_once_with(doc)
			self.assertIsNone(result["total_km"])

	def test_record_scope_is_enforced(self):
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "conditions", return_value={"account": ["in", ["allowed"]]}),
			patch.object(frappe, "db", Mock()) as db,
			patch.object(frappe, "get_all") as query,
			patch.object(frappe, "throw", side_effect=frappe.PermissionError),
		):
			db.exists.return_value = False
			with self.assertRaises(frappe.PermissionError):
				admin.duty_route("other-duty")
			query.assert_not_called()
			self.assertEqual(db.exists.call_args.args[1]["account"], ["in", ["allowed"]])

	def test_full_route_is_duty_scoped_and_stops_at_duty_off(self):
		doc = frappe._dict(
			name="duty",
			account="allowed",
			started_at=datetime(2026, 11, 17, 9),
			ended_at=datetime(2026, 11, 17, 18),
			status="Finalized",
			verified_km=12,
			estimated_km=13,
		)
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "conditions", return_value={}),
			patch.object(frappe, "db", Mock()),
			patch.object(frappe, "get_doc", return_value=doc),
			patch.object(frappe, "get_all", return_value=[]) as query,
			patch.object(
				api,
				"settings",
				return_value=frappe._dict(max_gap_seconds=300, max_speed_kmh=160, max_accuracy_m=50),
			),
			patch.object(api, "public_dates", side_effect=lambda value: value),
		):
			result = admin.duty_route("duty")
			filters = query.call_args_list[0].kwargs["filters"]
			self.assertEqual(filters["duty"], "duty")
			self.assertEqual(filters["account"], "allowed")
			self.assertEqual(filters["captured_at"], ["between", [doc.started_at, doc.ended_at]])
			self.assertEqual(query.call_args_list[0].kwargs["limit_page_length"], 0)
			self.assertEqual(result["points"], [])
			self.assertIsNone(result["total_km"], "GPS values must not masquerade as Google road KM")
			self.assertEqual(result["route_status"], "awaiting_google")
