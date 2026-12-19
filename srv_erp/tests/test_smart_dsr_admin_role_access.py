"""A named Smart DSR admin role grants access regardless of custom profile name."""

import unittest
from unittest.mock import patch

import frappe

from srv_erp.smart_dsr import admin, admin_permissions


class TestAdminRoleAccess(unittest.TestCase):
	def test_either_named_role_grants_access_with_custom_profile(self):
		for role in (admin_permissions.ADMIN_ROLE, admin_permissions.FINANCE_ROLE):
			with (
				self.subTest(role=role),
				patch.object(admin_permissions, "is_enabled_user", return_value=True),
				patch.object(frappe, "get_roles", return_value=[role]),
				patch.object(frappe.db, "get_value", return_value="finance-admin"),
			):
				self.assertTrue(admin_permissions.is_admin("custom-profile@example.invalid"))
				self.assertTrue(admin_permissions.can_override_duty("custom-profile@example.invalid"))

	def test_disabled_accounts_are_still_denied(self):
		with (
			patch.object(admin_permissions, "is_enabled_user", return_value=False),
			patch.object(frappe, "get_roles", return_value=[admin_permissions.ADMIN_ROLE]),
		):
			self.assertFalse(admin_permissions.is_admin("disabled@example.invalid"))


class TestAdminRoleProfileIntegration(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("dsr_admin_role_access")
		self.users = []
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="dsr_admin_role_access")
		for user in self.users:
			frappe.clear_cache(user=user)
		frappe.set_user(self.original_user)

	def user_with_profile(self, role):
		if not frappe.db.exists("Role", role):
			frappe.get_doc(dict(doctype="Role", role_name=role, desk_access=1)).insert(
				ignore_permissions=True
			)
		profile = frappe.get_doc(
			dict(
				doctype="Role Profile",
				role_profile="finance-admin-test-" + frappe.generate_hash(length=8),
				roles=[{"role": role}],
			)
		).insert(ignore_permissions=True)
		user = "dsr-admin-role-" + frappe.generate_hash(length=10) + "@example.invalid"
		frappe.get_doc(
			dict(
				doctype="User",
				email=user,
				first_name="Role Access Test",
				enabled=1,
				user_type="System User",
				send_welcome_email=0,
				role_profile_name=profile.name,
			)
		).insert(ignore_permissions=True)
		self.users.append(user)
		return user

	def test_custom_profile_with_either_role_opens_page_and_admin_apis(self):
		for role in (admin_permissions.ADMIN_ROLE, admin_permissions.FINANCE_ROLE):
			with self.subTest(role=role):
				frappe.set_user("Administrator")
				user = self.user_with_profile(role)
				frappe.set_user(user)
				self.assertIn(role, frappe.get_roles())
				self.assertTrue(frappe.get_doc("Page", "smart-dsr").is_permitted())
				self.assertTrue(admin_permissions.is_admin())
				admin_permissions.require_admin()
				admin_permissions.require_finance()
				admin_permissions.require_duty_override()
				boot = frappe._dict()
				admin_permissions.add_admin_access_to_boot(boot)
				self.assertTrue(boot.smart_dsr_admin_access)
				profile = admin.bootstrap()
				self.assertTrue(profile["can_override_duty"])
				self.assertTrue(profile["can_finance"])
				self.assertFalse(profile["can_manage_users"])
				with self.assertRaises(frappe.PermissionError):
					admin_permissions.require_administrator()

	def test_smart_dsr_access_deactivation_still_blocks_named_role(self):
		user = self.user_with_profile(admin_permissions.ADMIN_ROLE)
		frappe.db.set_value("User", user, "smart_dsr_disabled", 1)
		frappe.set_user(user)
		self.assertFalse(admin_permissions.is_admin())
		with self.assertRaises(frappe.PermissionError):
			admin_permissions.require_admin()
