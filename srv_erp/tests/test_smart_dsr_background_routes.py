"""Scheduled road KM is saved only for active duties and complete routes."""

import unittest
from datetime import datetime
from unittest.mock import patch

import frappe

from srv_erp.smart_dsr import background_routes
from srv_erp.smart_dsr.route_map import route_distance_summary


class TestBackgroundRoutes(unittest.TestCase):
	def setUp(self):
		self.now = datetime(2026, 12, 16, 12)
		self.doc = frappe._dict(
			name="duty", account="sales", status="Active", started_at=datetime(2026, 12, 16, 9)
		)
		self.changes = []
		self.doc.db_set = lambda *values, **kwargs: self.changes.append(values[0] if len(values) == 1 else {values[0]: values[1]})
		self.points = [
			{"captured_at": datetime(2026, 12, 16, 9), "latitude": 28.0, "longitude": 77.0, "accuracy": 5},
			{"captured_at": datetime(2026, 12, 16, 11), "latitude": 28.1, "longitude": 77.1, "accuracy": 5},
		]

	def refresh(self, result):
		with (
			patch.object(frappe, "get_doc", return_value=self.doc),
			patch.object(frappe, "get_all", return_value=self.points),
			patch.object(background_routes, "now_datetime", return_value=self.now),
			patch.object(background_routes.api, "settings", return_value=frappe._dict(max_speed_kmh=160)),
			patch.object(background_routes.google_routes, "calculate", return_value=result) as google,
		):
			background_routes.refresh_duty("duty")
			return google

	def test_saves_complete_active_route_without_creating_fuel_expense(self):
		self.refresh({"route_status": "ready", "total_km": 120.5})
		self.assertEqual(self.changes[1]["route_live_km"], 120.5)
		self.assertEqual(self.changes[1]["route_live_through"], self.points[-1]["captured_at"])
		self.doc.update(self.changes[1])
		self.assertEqual(route_distance_summary(self.doc)["total_km"], 120.5)

	def test_closed_duty_is_skipped(self):
		self.doc.status = "Closed"
		google = self.refresh({"route_status": "ready", "total_km": 100})
		google.assert_not_called()
		self.assertEqual(self.changes, [])

	def test_failed_route_keeps_previous_complete_distance(self):
		self.doc.route_live_km = 80
		self.doc.route_live_calculated_at = self.now.replace(hour=10)
		self.refresh({"route_status": "quota_exceeded", "total_km": None})
		self.assertEqual(len(self.changes), 1)
		self.assertEqual(route_distance_summary(self.doc)["total_km"], 80)

	def test_interval_prevents_repeated_google_calls(self):
		self.doc.route_update_attempted_at = self.now.replace(minute=55, hour=11)
		google = self.refresh({"route_status": "ready", "total_km": 120})
		google.assert_not_called()
		self.assertEqual(self.changes, [])
