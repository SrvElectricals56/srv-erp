"""Legacy reports expose the same explicit, audited admin delete workflow."""

import unittest
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import admin


class TestLegacyDSRDelete(unittest.TestCase):
	def test_unauthorized_user_cannot_delete(self):
		with patch.object(admin, "require_admin", side_effect=frappe.PermissionError):
			with self.assertRaises(frappe.PermissionError):
				admin.delete_dsr("report", "Delete test report", "key")

	def test_submitted_legacy_report_is_cancelled_then_deleted(self):
		doc = Mock(docstatus=1, flags=frappe._dict())
		doc.name = "legacy-report"
		doc.get.return_value = None
		doc.as_dict.return_value = {"name": doc.name, "docstatus": 1}
		receipt = frappe._dict(name="audit", record_id=doc.name, outcome="Applied")
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin, "locked_record", return_value=doc),
			patch.object(admin, "audit", return_value=receipt) as audit,
			patch.object(frappe, "get_all", return_value=["file"]),
			patch.object(frappe.db, "set_value") as move,
		):
			self.assertEqual(admin.delete_dsr(doc.name, "Delete legacy report", "key")["audit"], "audit")
			doc.cancel.assert_called_once()
			doc.delete.assert_called_once_with(ignore_permissions=True)
			self.assertEqual(audit.call_args.args[2]["docstatus"], 1)
			self.assertTrue(doc.flags.ignore_permissions)
			self.assertEqual(move.call_args.args[2]["attached_to_doctype"], "DSR Admin Audit")

	def test_smart_report_cannot_bypass_linked_duty_deletion(self):
		doc = frappe._dict(smart_dsr=1)
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin, "locked_record", return_value=doc),
		):
			with self.assertRaisesRegex(frappe.ValidationError, "Delete Duty"):
				admin.delete_dsr("report", "Delete test report", "key")

	def test_cancel_failure_prevents_deletion(self):
		doc = Mock(docstatus=1, flags=frappe._dict())
		doc.get.return_value = None
		doc.cancel.side_effect = frappe.LinkExistsError
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin, "locked_record", return_value=doc),
			patch.object(admin, "audit") as audit,
		):
			with self.assertRaises(frappe.LinkExistsError):
				admin.delete_dsr("report", "Delete test report", "key")
			doc.delete.assert_not_called()
			audit.assert_not_called()


class TestLegacyDSRDeleteIntegration(unittest.TestCase):
	def test_submitted_legacy_dsr_is_deleted_with_original_audit(self):
		import json

		from frappe.utils import getdate

		original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("legacy_delete_test")
		try:
			doc = frappe.get_doc(dict(doctype="DSR", date=getdate(), start_reading=0, end_reading=0))
			doc.insert(
				ignore_permissions=True,
				ignore_mandatory=True,
				set_name="legacy-delete-test-" + frappe.generate_hash(length=12),
			)
			doc.flags.ignore_mandatory = True
			doc.submit()
			self.assertEqual(doc.docstatus, 1)
			result = admin.delete_dsr(
				doc.name, "Rollback-only legacy deletion test", "legacy-delete:" + doc.name
			)
			self.assertFalse(frappe.db.exists("DSR", doc.name))
			snapshot = json.loads(frappe.db.get_value("DSR Admin Audit", result["audit"], "original_value"))
			self.assertEqual(snapshot["docstatus"], 1)
			self.assertEqual(snapshot["name"], doc.name)
		finally:
			frappe.db.rollback(save_point="legacy_delete_test")
			frappe.set_user(original_user)
