"""Installed-site accounting checks; all fixtures roll back and Google is mocked."""

import unittest
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from srv_erp.smart_dsr import api, google_routes


class TestFuelAccounting(unittest.TestCase):
	def setUp(self):
		frappe.db.savepoint("fuel_accounting_test")
		previous = frappe.session.user
		self.addCleanup(lambda: frappe.set_user(previous))
		self.addCleanup(lambda: frappe.db.rollback(save_point="fuel_accounting_test"))
		frappe.set_user("Administrator")
		self.doc = api.insert(
			"DSR Duty Session",
			account="Administrator",
			work_date=now_datetime().date(),
			daily_key=frappe.generate_hash(length=24),
			status="Active",
			started_at=now_datetime() - timedelta(hours=4),
			opening_balance=2000,
			fuel_rate=7,
			fuel_distance_source="Google road estimate",
			gps_exception="Accounting test",
		)
		report = frappe.get_doc(
			dict(doctype="DSR", date=self.doc.work_date, smart_dsr=1, smart_duty=self.doc.name)
		)
		report.flags.smart_dsr_write = True
		report.insert(ignore_permissions=True, ignore_mandatory=True, set_name="FUEL-TEST-" + self.doc.name)
		self.doc.dsr = report.name
		api.save(self.doc)
		for target, values in [
			(
				"srv_erp.smart_dsr.api.locked_exists",
				{
					"side_effect": lambda dt, filters: (
						dt == "DSR Dealer Activity" and filters.get("status") == "Completed"
					)
				},
			),
			("srv_erp.smart_dsr.night_stay.duty_off_wait", {"return_value": {"remaining_seconds": 0}}),
			("srv_erp.smart_dsr.meal_expenses.post_due_meals", {"return_value": []}),
		]:
			mock = patch(target, **values)
			mock.start()
			self.addCleanup(mock.stop)

	def test_closing_and_retry_settle_one_expense_and_same_dsr(self):
		with patch.object(
			google_routes, "calculate", return_value={"route_status": "ready", "total_km": 120.1234}
		) as google:
			result = api.end_workday(self.doc.name)
			api.end_workday(self.doc.name)
			google.assert_called_once()
		self.doc.reload()
		self.assertEqual(self.doc.status, "Finalized")
		self.assertAlmostEqual(self.doc.fuel_distance_km, 120.1234)
		self.assertEqual(self.doc.fuel_reimbursement, 840.86)
		self.assertEqual(self.doc.closing_balance, 1159.14)
		self.assertEqual(result["expense_total"], 840.86)
		profile = api.bootstrap()
		listed = next(row for row in profile["duties"] if row["name"] == self.doc.name)
		self.assertEqual(listed["closing_balance"], 1159.14)
		expenses = frappe.get_all(
			"DSR Expense Record", filters={"duty": self.doc.name}, fields=["name", "amount", "category"]
		)
		self.assertEqual(len(expenses), 1)
		self.assertEqual(expenses[0].category, "Fuel Reimbursement")
		self.assertEqual(expenses[0].amount, 840.86)
		self.assertEqual(self.doc.fuel_expense, expenses[0].name)
		self.assertEqual(
			frappe.db.count("DSR Cash Ledger", {"duty": self.doc.name, "transaction_type": "Cash Expense"}), 1
		)
		report = frappe.get_doc("DSR", self.doc.dsr)
		self.assertEqual(report.docstatus, 1)
		self.assertAlmostEqual(report.km_travelled, 120.1234)
		self.assertEqual(report.amount_for_travel, 840.86)
		self.assertEqual(report.total_amount, 840.86)
		self.assertEqual(report.closing_balance, 1159.14)

	def test_provider_failure_does_not_close_or_post_fuel(self):
		with patch.object(
			google_routes, "calculate", return_value={"route_status": "quota_exceeded", "total_km": None}
		):
			with self.assertRaises(frappe.ValidationError):
				api.end_workday(self.doc.name)
		self.doc.reload()
		self.assertEqual(self.doc.status, "Active")
		self.assertEqual(frappe.db.count("DSR Expense Record", {"duty": self.doc.name}), 0)
		self.assertEqual(frappe.db.count("DSR Cash Ledger", {"duty": self.doc.name}), 0)
