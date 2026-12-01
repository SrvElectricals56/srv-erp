"""Smart DSR role opens the salesperson page without granting admin privileges."""

import unittest
from unittest.mock import patch

import frappe

from srv_erp.smart_dsr import access, admin, admin_permissions, api, security


class TestSmartDSRRoleAccess(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("smart_dsr_role_access")
		self.users = []
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="smart_dsr_role_access")
		for user in self.users:
			frappe.clear_cache(user=user)
		frappe.set_user(self.original_user)

	def make_user(self, role):
		profile = frappe.get_doc(
			dict(
				doctype="Role Profile",
				role_profile="dsr-page-test-" + frappe.generate_hash(length=8),
				roles=[{"role": role}],
			)
		).insert(ignore_permissions=True)
		user = "dsr-page-role-" + frappe.generate_hash(length=10) + "@example.invalid"
		frappe.get_doc(
			dict(
				doctype="User",
				email=user,
				first_name="Smart DSR Page Test",
				enabled=1,
				user_type="System User",
				send_welcome_email=0,
				role_profile_name=profile.name,
			)
		).insert(ignore_permissions=True)
		self.users.append(user)
		frappe.set_user(user)
		return user

	def test_custom_profile_smart_dsr_role_opens_page_and_own_apis(self):
		user = self.make_user(access.SMART_DSR_ROLE)
		self.assertIn("Smart DSR", frappe.get_roles())
		self.assertNotIn("Sales Person", frappe.get_roles())
		self.assertTrue(frappe.get_doc("Page", "smart-dsr").is_permitted())
		self.assertEqual(security.account_for(), user)
		profile = api.bootstrap()
		self.assertEqual(profile["account"], user)
		self.assertFalse(profile["can_admin"])
		boot = frappe._dict()
		access.add_access_to_boot(boot)
		self.assertTrue(boot.smart_dsr_access)
		self.assertTrue(security.permission(frappe._dict(account=user), permission_type="read"))
		self.assertFalse(security.permission(frappe._dict(account="Administrator"), permission_type="read"))

	def test_smart_dsr_role_does_not_grant_admin_or_overdues_register_access(self):
		self.make_user(access.SMART_DSR_ROLE)
		self.assertFalse(admin_permissions.is_admin())
		with self.assertRaises(frappe.PermissionError):
			admin.bootstrap()
		self.assertFalse(frappe.get_doc("Page", "overdues").is_permitted())
		self.assertFalse(frappe.has_permission("Dealer Overdue", "read"))

	def test_deactivated_smart_dsr_access_still_blocks_the_role(self):
		user = self.make_user(access.SMART_DSR_ROLE)
		frappe.set_user("Administrator")
		frappe.db.set_value("User", user, "smart_dsr_disabled", 1)
		frappe.set_user(user)
		self.assertFalse(access.can_access())
		with self.assertRaises(frappe.PermissionError):
			security.account_for()

	def test_smart_dsr_role_is_eligible_for_vehicle_allocation(self):
		user = self.make_user(access.SMART_DSR_ROLE)
		# A new test user has no allocated vehicles; no real vehicle is changed.
		api.prepare_vehicle_allocation(user)

	def test_overdues_role_alone_cannot_open_smart_dsr(self):
		self.make_user("Overdues")
		self.assertFalse(access.can_access())
		self.assertFalse(frappe.get_doc("Page", "smart-dsr").is_permitted())
		with self.assertRaises(frappe.PermissionError):
			security.account_for()
