"""Rollback-only coverage for expanded inline DSR editing."""

import json
import unittest
from unittest.mock import patch

import frappe
from frappe.utils import getdate, now_datetime

from srv_erp.smart_dsr import admin, admin_edit, admin_override, api


class TestExpandedAdminEdit(unittest.TestCase):
	def setUp(self):
		self.user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("expanded_dsr_edit")
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.db.rollback(save_point="expanded_dsr_edit")
		frappe.set_user(self.user)

	def report(self):
		doc = frappe.get_doc(dict(doctype="DSR", date=getdate(), start_reading=0, end_reading=0))
		doc.insert(
			ignore_permissions=True,
			ignore_mandatory=True,
			set_name="edit-test-" + frappe.generate_hash(length=12),
		)
		doc.flags.ignore_mandatory = True
		doc.submit()
		return doc

	def test_submitted_legacy_details_and_child_rows_edit_in_place(self):
		doc = self.report()
		result = admin.edit_dsr(
			doc.name,
			{
				"miscellaneous_informations": "Admin revised note",
				"opening_balance": 100,
				"start_reading": 10,
				"end_reading": 25,
				"lead": [{"party_name": "Inline lead", "money_collected": 12.5, "remarks": "Updated"}],
			},
			"Inline admin edit",
			"edit-legacy:" + doc.name,
		)
		doc.reload()
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(doc.miscellaneous_informations, "Admin revised note")
		self.assertEqual(doc.km_travelled, 15)
		self.assertEqual(doc.money_collected_total, 12.5)
		self.assertEqual(doc.closing_balance, 112.5)
		self.assertEqual(doc.lead[0].party_name, "Inline lead")
		self.assertEqual(frappe.db.get_value("DSR Admin Audit", result["audit"], "record_id"), doc.name)
		row = doc.lead[0]
		admin.edit_dsr(
			doc.name,
			{"lead": [{"name": row.name, "party_name": "Same row", "money_collected": 5}]},
			"Edit existing row",
			"edit-row:" + doc.name,
		)
		doc.reload()
		self.assertEqual(doc.lead[0].name, row.name)
		self.assertEqual(doc.closing_balance, 105)
		admin.edit_dsr(doc.name, {"lead": []}, "Remove row", "remove-row:" + doc.name)
		doc.reload()
		self.assertEqual(len(doc.lead), 0)
		self.assertEqual(doc.closing_balance, 100)

	def test_duty_cash_and_reimbursements_are_editable_and_ledger_balances_match(self):
		doc = api.insert(
			"DSR Duty Session",
			account="Administrator",
			work_date=getdate(),
			status="Closed",
			started_at=now_datetime(),
			daily_key=frappe.generate_hash(length=24),
			opening_balance=10,
		)
		api.ledger(doc, "Opening", 10, doc.doctype, doc.name, "opening:" + doc.name)
		admin.correct_metadata(
			"duties",
			doc.name,
			{"opening_balance": 25, "closing_balance": 40, "fuel_reimbursement": 7, "meal_allowance": 3},
			"Update duty cash",
			"edit-cash:" + doc.name,
		)
		doc.reload()
		self.assertEqual(doc.opening_balance, 25)
		self.assertEqual(doc.closing_balance, 40)
		self.assertEqual(api.cash_balance(doc), 40)
		self.assertEqual(doc.fuel_reimbursement, 7)
		self.assertEqual(doc.meal_allowance, 3)
		self.assertEqual(
			frappe.db.get_value(
				"DSR Cash Ledger", {"duty": doc.name, "transaction_type": "Opening"}, "amount"
			),
			25,
		)
		self.assertEqual(
			frappe.db.get_value(
				"DSR Cash Ledger", {"duty": doc.name, "transaction_type": "Authorized Adjustment"}, "amount"
			),
			15,
		)

	def test_system_fields_cannot_be_injected(self):
		doc = self.report()
		for key in ("owner", "docstatus", "smart_dsr", "total_amount"):
			with self.subTest(key=key), self.assertRaises(frappe.ValidationError):
				admin.edit_dsr(doc.name, {key: 1}, "Bad field test", "bad-field:" + key + doc.name)

	def test_foreign_child_row_cannot_be_injected(self):
		doc = self.report()
		with self.assertRaises(frappe.PermissionError):
			admin.edit_dsr(
				doc.name,
				{"lead": [{"name": "foreign-row", "party_name": "Injected"}]},
				"Bad row test",
				"bad-row:" + doc.name,
			)

	def test_admin_status_edit_can_finalize_without_meter_evidence(self):
		doc = api.insert(
			"DSR Duty Session",
			account="Administrator",
			work_date=getdate(),
			status="Closed",
			started_at=now_datetime(),
			daily_key=frappe.generate_hash(length=24),
			odometer_required=1,
		)
		report = frappe.get_doc(dict(doctype="DSR", date=doc.work_date, smart_dsr=1, smart_duty=doc.name))
		report.flags.smart_dsr_write = True
		report.insert(ignore_permissions=True, ignore_mandatory=True, set_name="SMART-DSR-" + doc.name)
		doc.dsr = report.name
		api.save(doc)
		admin.correct_metadata(
			"duties", doc.name, {"status": "Finalized"}, "Admin status correction", "edit-status:" + doc.name
		)
		doc.reload()
		report.reload()
		self.assertEqual(doc.status, "Finalized")
		self.assertEqual(report.docstatus, 1)
		self.assertIsNotNone(doc.ended_at)

	def test_legacy_opening_and_closing_can_be_saved_together_and_adjustment_persists(self):
		doc = self.report()
		result = admin.edit_dsr(
			doc.name,
			{
				"opening_balance": 100,
				"closing_balance": 90,
				"lead": [{"party_name": "Cash lead", "money_collected": 12.5}],
			},
			"Correct opening and closing",
			"legacy-balances:" + doc.name,
		)
		doc.reload()
		self.assertEqual(doc.opening_balance, 100)
		self.assertEqual(doc.closing_balance, 90)
		self.assertEqual(doc.admin_closing_adjustment, -22.5)
		self.assertEqual(doc.docstatus, 1)
		snapshot = json.loads(frappe.db.get_value("DSR Admin Audit", result["audit"], "updated_value"))
		self.assertEqual(snapshot["admin_closing_adjustment"], -22.5)
		admin.edit_dsr(
			doc.name,
			{"miscellaneous_informations": "Keep cash correction"},
			"Note only",
			"legacy-note:" + doc.name,
		)
		doc.reload()
		self.assertEqual(doc.closing_balance, 90)
		admin.edit_dsr(doc.name, {"opening_balance": 120}, "Update opening", "legacy-opening:" + doc.name)
		doc.reload()
		self.assertEqual(doc.closing_balance, 110)
		admin.edit_dsr(doc.name, {"closing_balance": 0}, "Set closing to zero", "legacy-zero:" + doc.name)
		doc.reload()
		self.assertEqual(doc.closing_balance, 0)

	def test_guest_cannot_set_legacy_closing_adjustment_through_document_save(self):
		doc = self.report()
		frappe.set_user("Guest")
		doc.admin_closing_adjustment = 50
		doc.flags.ignore_permissions = True
		doc.flags.ignore_validate_update_after_submit = True
		with self.assertRaises(frappe.PermissionError):
			doc.save(ignore_permissions=True)
		frappe.set_user("Administrator")
		doc.reload()
		self.assertEqual(doc.admin_closing_adjustment, 0)
