"""Permission and deletion boundary checks without changing business records."""

import unittest
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import admin, admin_permissions, api


class TestAdminControls(unittest.TestCase):
	def test_administrator_role_grants_panel_access(self):
		with (
			patch.object(admin_permissions, "is_enabled_user", return_value=True),
			patch.object(frappe, "get_roles", return_value=["Administrator"]),
		):
			self.assertTrue(admin_permissions.is_admin("admin-role@example.invalid"))

	def test_disabled_administrator_role_is_denied(self):
		with patch.object(admin_permissions, "is_enabled_user", return_value=False):
			self.assertFalse(admin_permissions.is_admin("admin-role@example.invalid"))

	def test_delete_requires_panel_permission(self):
		with patch.object(admin, "require_admin", side_effect=frappe.PermissionError):
			with self.assertRaises(frappe.PermissionError):
				admin.delete_duty("duty", "Cleanup unused draft", "delete-key")

	def test_finalized_duty_cannot_be_deleted(self):
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "can_override_duty", return_value=False),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin, "locked_record", return_value=frappe._dict(status="Finalized")),
			patch.object(admin, "audit") as audit,
		):
			with self.assertRaises(frappe.ValidationError):
				admin.delete_duty("duty", "Cleanup unused draft", "delete-key")
			audit.assert_not_called()

	def test_duplicate_delete_returns_original_audit(self):
		receipt = frappe._dict(name="audit", record_id="duty", transaction_id=None, outcome="Applied")
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "can_override_duty", return_value=False),
			patch.object(admin, "prior", return_value=receipt),
			patch.object(admin, "locked_record") as locked,
		):
			self.assertEqual(
				admin.delete_duty("duty", "Cleanup unused draft", "delete-key")["audit"], "audit"
			)
			locked.assert_not_called()

	def test_panel_admin_uses_linked_deletion_even_without_old_override_flag(self):
		doc = frappe._dict(status="Active", dsr=None)
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "can_override_duty", return_value=False),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin, "locked_record", return_value=doc),
			patch("srv_erp.smart_dsr.admin_delete.delete", return_value={"outcome": "Applied"}) as delete,
		):
			self.assertEqual(
				admin.delete_duty("duty", "Delete linked duty", "delete-key"), {"outcome": "Applied"}
			)
			delete.assert_called_once_with(doc, None, "Delete linked duty", "delete-key")
