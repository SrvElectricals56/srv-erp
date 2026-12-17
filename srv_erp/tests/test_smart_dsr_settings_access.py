"""Settings changes are limited to the administrator account/profile and retain value validation."""

import unittest
from unittest.mock import Mock, patch

import frappe

from srv_erp.smart_dsr import security


class TestDSRSettingsAccess(unittest.TestCase):
	@staticmethod
	def throw(message, exc=frappe.ValidationError, **kwargs):
		raise exc(message)

	@staticmethod
	def settings(**values):
		return frappe._dict(
			doctype="DSR Settings",
			max_accuracy_m=50,
			max_speed_kmh=160,
			max_gap_seconds=300,
			interruption_minutes=10,
			retention_days=365,
			**values,
		)

	def test_settings_save_access_matrix(self):
		for user, profile, enabled, disabled, roles, allowed in (
			("Administrator", None, True, False, [], True),
			("profile-admin", "Administrator", True, False, ["System Manager"], True),
			("sales-manager", "Sales Manager", True, False, ["System Manager"], False),
			("system-manager", None, True, False, ["System Manager"], False),
			("role-admin", "Sales", True, False, ["Smart DSR Administrator"], False),
			("finance-admin", "Sales", True, False, ["Smart DSR Financial Administrator"], False),
			("disabled-admin", "Administrator", False, False, ["System Manager"], False),
			("dsr-disabled-admin", "Administrator", True, True, ["System Manager"], False),
			("Guest", None, True, False, [], False),
		):
			with self.subTest(user=user):
				db = Mock()
				db.has_column.return_value = True
				db.get_value.side_effect = lambda dt, name, field: {
					"enabled": enabled,
					"smart_dsr_disabled": disabled,
					"role_profile_name": profile,
				}[field]
				with (
					patch.object(frappe, "session", frappe._dict(user=user)),
					patch.object(frappe, "db", db),
					patch.object(frappe, "get_roles", return_value=roles),
					patch.object(frappe, "throw", side_effect=self.throw),
				):
					self.assertEqual(security.can_manage_settings(), allowed)
					if allowed:
						security.SmartDocument.validate(self.settings())
					else:
						with self.assertRaises(frappe.PermissionError):
							security.SmartDocument.validate(self.settings())

	def test_profile_admin_still_cannot_save_negative_rates(self):
		with (
			patch.object(security, "can_manage_settings", return_value=True),
			patch.object(frappe, "throw", side_effect=self.throw),
		):
			with self.assertRaisesRegex(frappe.ValidationError, "cannot be negative"):
				security.SmartDocument.validate(self.settings(petrol_rate=-1))

	def test_profile_admin_still_cannot_save_zero_tracking_thresholds(self):
		doc = self.settings()
		doc.max_gap_seconds = 0
		with (
			patch.object(security, "can_manage_settings", return_value=True),
			patch.object(frappe, "throw", side_effect=self.throw),
		):
			with self.assertRaisesRegex(frappe.ValidationError, "must be positive"):
				security.SmartDocument.validate(doc)

	def test_non_settings_documents_still_require_service_writes(self):
		doc = frappe._dict(
			doctype="DSR Duty Session",
			is_new=lambda: False,
			flags=frappe._dict(smart_dsr_write=False),
		)
		with patch.object(frappe, "throw", side_effect=self.throw):
			with self.assertRaisesRegex(frappe.PermissionError, "audit trail"):
				security.SmartDocument.validate(doc)
