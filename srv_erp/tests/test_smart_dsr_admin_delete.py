"""Rollback-only deletion checks using real linked records without Customer fixtures."""

import json
import unittest
from unittest.mock import patch

import frappe
from frappe.utils import getdate, now_datetime

from srv_erp.smart_dsr import admin, api


class TestAdminDutyDelete(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("admin_delete_test")
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.db.rollback(save_point="admin_delete_test")
		frappe.set_user(self.original_user)

	def duty(self):
		return api.insert(
			"DSR Duty Session",
			account="Administrator",
			work_date=getdate(),
			status="Active",
			started_at=now_datetime(),
			daily_key=frappe.generate_hash(length=24),
		)

	def test_linked_travel_break_expense_and_ledger_are_deleted_and_audited(self):
		doc = self.duty()
		point = api.insert(
			"DSR GPS Point",
			account=doc.account,
			duty=doc.name,
			latitude=28,
			longitude=77,
			accuracy=5,
			point_key=frappe.generate_hash(length=24),
		)
		api.insert("DSR Travel Leg", account=doc.account, duty=doc.name, to_point=point.name)
		api.insert("DSR Break", account=doc.account, duty=doc.name, started_at=now_datetime())
		api.insert(
			"DSR Expense Record",
			account=doc.account,
			duty=doc.name,
			category="Fuel Reimbursement",
			amount=20,
			request_key=frappe.generate_hash(length=24),
		)
		api.ledger(doc, "Opening", 100, doc.doctype, doc.name, "test-open:" + doc.name)
		doc.last_point = point.name
		api.save(doc)
		report = frappe.get_doc(dict(doctype="DSR", date=doc.work_date, smart_dsr=1, smart_duty=doc.name))
		report.flags.smart_dsr_write = True
		report.insert(ignore_permissions=True, ignore_mandatory=True, set_name="SMART-DSR-" + doc.name)
		doc.dsr = report.name
		api.save(doc)
		key = "delete-test:" + doc.name
		result = admin.delete_duty(doc.name, "Delete linked test duty", key)
		self.assertFalse(frappe.db.exists("DSR Duty Session", doc.name))
		self.assertFalse(frappe.db.exists("DSR", report.name))
		for dt in ("DSR GPS Point", "DSR Travel Leg", "DSR Break", "DSR Expense Record", "DSR Cash Ledger"):
			self.assertFalse(frappe.db.exists(dt, {"duty": doc.name}))
		snapshot = json.loads(frappe.db.get_value("DSR Admin Audit", result["audit"], "original_value"))
		self.assertEqual(len(snapshot["linked_records"]), 5)
		self.assertEqual(admin.delete_duty(doc.name, "Delete linked test duty", key), result)

	def test_posted_payment_blocks_before_any_deletion(self):
		doc = self.duty()
		with (
			patch("srv_erp.smart_dsr.admin_delete.require_duty_override"),
			patch(
				"srv_erp.smart_dsr.admin_delete.frappe.get_all",
				side_effect=lambda dt, **kw: ["collection"] if dt == "DSR Collection" else [],
			),
			patch(
				"srv_erp.smart_dsr.admin_delete.frappe.get_doc",
				return_value=frappe._dict(
					doctype="DSR Collection", name="collection", account=doc.account, payment_entry="PE-test"
				),
			),
			patch.object(frappe.db, "get_value", return_value=1),
			patch.object(admin, "audit") as audit,
		):
			from srv_erp.smart_dsr.admin_delete import delete

			with self.assertRaisesRegex(frappe.ValidationError, "Cancel Payment Entry"):
				delete(doc, None, "Delete linked duty", "payment-key")
			audit.assert_not_called()
		self.assertTrue(frappe.db.exists("DSR Duty Session", doc.name))
