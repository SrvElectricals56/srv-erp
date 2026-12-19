"""Financial settlement uses full Google road KM, with one cash deduction per expense."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import api, fuel_expenses
from srv_erp.smart_dsr.route_map import route_distance_summary


class TestFuelSettlement(unittest.TestCase):
	def setUp(self):
		self.doc = frappe._dict(
			name="duty-1",
			account="sales@example.invalid",
			status="Closed",
			started_at=datetime(2026, 12, 16, 9),
			ended_at=datetime(2026, 12, 16, 19),
			verified_km=20,
			fuel_rate=7,
			fuel_distance_source="Google road estimate",
			opening_balance=2000,
		)
		self.expense = None
		self.movements = []

	def insert(self, dt, **values):
		self.expense = frappe._dict(doctype=dt, name="fuel-expense", posting_status="Recorded", **values)
		return self.expense

	def settle(self, km=120, status="ready"):
		with (
			patch.object(frappe, "get_all", return_value=[{"captured_at": self.doc.started_at}]) as points,
			patch.object(api, "settings", return_value=frappe._dict(max_speed_kmh=160)),
			patch.object(
				fuel_expenses.google_routes,
				"calculate",
				return_value={
					"route_status": status,
					"total_km": km,
					"route_message": "Routing unavailable",
				},
			) as google,
			patch.object(api, "repeated", side_effect=lambda *args: self.expense),
			patch.object(api, "insert", side_effect=self.insert),
			patch.object(api, "save"),
			patch.object(api, "ledger", side_effect=lambda *args: self.movements.append(args)),
			patch.object(frappe, "throw", side_effect=frappe.ValidationError),
		):
			fuel_expenses.settle(self.doc)
			return points, google

	def test_google_distance_is_used_and_same_duty_expense_deducts_cash(self):
		points, google = self.settle()
		self.assertEqual(self.doc.fuel_distance_km, 120)
		self.assertEqual(api.fuel_entitlement(self.doc), 840)
		self.assertEqual(self.expense.duty, self.doc.name)
		self.assertEqual(self.expense.category, "Fuel Reimbursement")
		self.assertEqual(self.expense.amount, 840)
		self.assertEqual(self.doc.fuel_expense, self.expense.name)
		self.assertEqual(sum(row[2] for row in self.movements), -840)
		self.assertEqual(points.call_args.kwargs["filters"]["account"], self.doc.account)
		google.assert_called_once()
		with (
			patch.object(api, "cash_movements", return_value=[row[2] for row in self.movements]),
		):
			self.assertEqual(api.cash_balance(self.doc), 1160)

	def test_retry_reuses_settlement_without_google_or_duplicate_cash(self):
		self.settle()
		_, google = self.settle(km=999)
		google.assert_not_called()
		self.assertEqual(self.expense.amount, 840)
		self.assertEqual(len(self.movements), 1)

	def test_reclosed_draft_adjusts_same_expense_by_difference(self):
		self.settle()
		self.doc.ended_at += timedelta(hours=1)
		self.settle(km=150)
		self.assertEqual(self.doc.fuel_expense, "fuel-expense")
		self.assertEqual(self.expense.amount, 1050)
		self.assertEqual([row[2] for row in self.movements], [-840, -210])

	def test_unavailable_incomplete_or_invalid_google_result_never_charges(self):
		for km, status in [
			(None, "quota_exceeded"),
			(100, "unavailable"),
			(float("nan"), "ready"),
			(-1, "ready"),
		]:
			with self.subTest(km=km, status=status):
				with self.assertRaises(frappe.ValidationError):
					self.settle(km, status)
				self.assertIsNone(self.expense)
				self.assertEqual(self.movements, [])

	def test_active_or_no_visit_duty_does_not_post_fuel(self):
		for changes in [{"status": "Active"}, {"status": "Closed", "no_visit_duty": 1}]:
			self.doc.update(changes)
			_, google = self.settle()
			google.assert_not_called()
		self.assertEqual(self.movements, [])

	def test_pending_new_duty_has_no_verified_gps_fuel_fallback(self):
		self.doc.status = "Active"
		self.assertEqual(api.fuel_entitlement(self.doc), 0)
		self.doc.fuel_distance_source = None
		self.doc.status = "Finalized"
		self.assertEqual(api.fuel_entitlement(self.doc), 140)

	def test_settled_distance_is_available_to_summary_and_admin(self):
		self.settle()
		self.assertEqual(route_distance_summary(self.doc)["total_km"], 120)

	def test_cash_balance_includes_only_automatic_fuel_not_manual_expenses(self):
		self.doc.fuel_expense = "automatic"
		expenses = [
			frappe._dict(name="automatic", category="Fuel Reimbursement"),
			frappe._dict(name="manual", category="Fuel Reimbursement"),
		]
		movements = [
			frappe._dict(
				name=name,
				amount=-100,
				transaction_type="Cash Expense",
				source_type="DSR Expense Record",
				source_name=name,
			)
			for name in ["automatic", "manual"]
		]
		with patch.object(frappe, "db", Mock()) as db, patch.object(frappe, "get_all", return_value=expenses):
			db.sql.return_value = movements
			self.assertEqual(api.cash_movements(self.doc), [-100])

	def test_manual_fuel_and_reserved_keys_are_rejected(self):
		for category, key in [
			("Fuel Reimbursement", "manual-fuel-key"),
			("Other Expense", "duty-off-fuel:duty-1"),
		]:
			with (
				patch.object(api, "repeated", return_value=None),
				patch.object(frappe, "throw", side_effect=frappe.ValidationError),
			):
				with self.assertRaises(frappe.ValidationError):
					api.record_expense_document(self.doc, category, 1, 1, key)
