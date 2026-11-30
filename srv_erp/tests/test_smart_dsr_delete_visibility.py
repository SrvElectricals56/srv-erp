"""A deleted report must disappear from both owner and control-panel queries."""

import unittest

import frappe
from frappe.utils import getdate, now_datetime

from srv_erp.smart_dsr import admin, api


class TestDSRDeleteVisibility(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("dsr_delete_visibility")
		self.user = None
		self.addCleanup(self.cleanup)
		if not frappe.db.exists("Role Profile", "Sales"):
			frappe.get_doc(
				dict(
					doctype="Role Profile",
					role_profile="Sales",
					roles=[{"role": "Sales Person"}, {"role": "Sales User"}],
				)
			).insert(ignore_permissions=True)
		self.user = "dsr-delete-visibility-" + frappe.generate_hash(length=10) + "@example.invalid"
		frappe.get_doc(
			dict(
				doctype="User",
				email=self.user,
				first_name="Delete Visibility Test",
				enabled=1,
				user_type="System User",
				send_welcome_email=0,
				role_profile_name="Sales",
			)
		).insert(ignore_permissions=True)
		frappe.set_user(self.user)

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="dsr_delete_visibility")
		if self.user:
			frappe.clear_cache(user=self.user)
		frappe.set_user(self.original_user)

	def smart_report(self):
		duty = api.insert(
			"DSR Duty Session",
			account=self.user,
			work_date=getdate(),
			status="Closed",
			started_at=now_datetime(),
			ended_at=now_datetime(),
			daily_key=frappe.generate_hash(length=24),
			opening_balance=100,
			closing_balance=100,
		)
		api.ledger(duty, "Opening", 100, duty.doctype, duty.name, "opening:" + duty.name)
		report = frappe.get_doc(dict(doctype="DSR", date=getdate(), smart_dsr=1, smart_duty=duty.name))
		report.flags.smart_dsr_write = True
		report.insert(ignore_permissions=True, ignore_mandatory=True, set_name="SMART-DSR-" + duty.name)
		duty.dsr = report.name
		api.save(duty)
		return duty, report

	def admin_rows(self, dataset):
		return admin.list_records(dataset, {"account": self.user, "all_dates": True}, page_size=100)["rows"]

	def test_smart_duty_deletion_disappears_from_owner_history_and_both_admin_lists(self):
		deleted, report = self.smart_report()
		kept, kept_report = self.smart_report()
		self.assertIn(deleted.name, {row["name"] for row in api.bootstrap()["duties"]})
		frappe.set_user("Administrator")
		self.assertIn(deleted.name, {row["name"] for row in self.admin_rows("duties")})
		self.assertIn(report.name, {row["name"] for row in self.admin_rows("dsrs")})
		result = admin.delete_duty(
			deleted.name, "Rollback-only cross-view deletion check", "visibility:" + deleted.name
		)
		self.assertNotIn(deleted.name, {row["name"] for row in self.admin_rows("duties")})
		self.assertNotIn(report.name, {row["name"] for row in self.admin_rows("dsrs")})
		self.assertIn(kept.name, {row["name"] for row in self.admin_rows("duties")})
		self.assertTrue(frappe.db.exists("DSR", kept_report.name))
		self.assertTrue(frappe.db.exists("DSR Admin Audit", result["audit"]))
		frappe.set_user(self.user)
		profile = api.bootstrap()
		self.assertNotIn(deleted.name, {row["name"] for row in profile["duties"]})
		self.assertIn(kept.name, {row["name"] for row in profile["duties"]})
		self.assertEqual(profile["current"]["duty"]["name"], kept.name)
		with self.assertRaises(frappe.DoesNotExistError):
			api.summary(deleted.name)

	def test_legacy_dsr_deletion_disappears_from_owner_list_and_admin_records(self):
		report = frappe.get_doc(dict(doctype="DSR", date=getdate(), start_reading=0, end_reading=0))
		report.insert(
			ignore_permissions=True,
			ignore_mandatory=True,
			set_name="legacy-visibility-" + frappe.generate_hash(length=12),
		)
		owner_rows = frappe.get_list("DSR", filters={"name": report.name}, pluck="name")
		self.assertIn(report.name, owner_rows)
		frappe.set_user("Administrator")
		self.assertIn(report.name, {row["name"] for row in self.admin_rows("dsrs")})
		result = admin.delete_dsr(
			report.name, "Rollback-only legacy cross-view deletion check", "legacy-visibility:" + report.name
		)
		self.assertNotIn(report.name, {row["name"] for row in self.admin_rows("dsrs")})
		self.assertTrue(frappe.db.exists("DSR Admin Audit", result["audit"]))
		frappe.set_user(self.user)
		self.assertEqual(frappe.get_list("DSR", filters={"name": report.name}, pluck="name"), [])
