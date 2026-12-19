"""Dedicated Overdues role access stays separate from accounting write access."""

import unittest

import frappe

from srv_erp import overdues
from srv_erp.overdues_permissions import OVERDUES_ROLE, add_access_to_boot


class TestOverduesRoleAccess(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("overdues_role_test")
		self.users = []
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="overdues_role_test")
		for user in self.users:
			frappe.clear_cache(user=user)
		frappe.set_user(self.original_user)

	def make_user(self, role):
		profile = frappe.get_doc(
			dict(
				doctype="Role Profile",
				role_profile="overdues-profile-test-" + frappe.generate_hash(length=8),
				roles=[{"role": role}],
			)
		).insert(ignore_permissions=True)
		user = "overdues-role-" + frappe.generate_hash(length=10) + "@example.invalid"
		frappe.get_doc(
			dict(
				doctype="User",
				email=user,
				first_name="Overdues Access Test",
				user_type="System User",
				enabled=1,
				send_welcome_email=0,
				role_profile_name=profile.name,
			)
		).insert(ignore_permissions=True)
		self.users.append(user)
		frappe.set_user(user)
		return user

	def test_custom_profile_with_overdues_role_opens_page_and_reads_register(self):
		self.make_user(OVERDUES_ROLE)
		self.assertTrue(frappe.get_doc("Page", "overdues").is_permitted())
		self.assertTrue(frappe.has_permission("Dealer Overdue", "read"))
		self.assertTrue(frappe.has_permission("Dealer Overdue Receipt", "read"))
		data = overdues.get_overdues()
		self.assertIn("rows", data)
		self.assertFalse(data["can_create"])
		self.assertFalse(data["can_receive"])
		self.assertFalse(data["can_export"])
		boot = frappe._dict()
		add_access_to_boot(boot)
		self.assertTrue(boot.overdues_access)

	def test_overdues_role_does_not_grant_accounting_or_write_permissions(self):
		self.make_user(OVERDUES_ROLE)
		for dt, permission in (
			("Dealer Overdue", "create"),
			("Dealer Overdue", "write"),
			("Dealer Overdue", "delete"),
			("Dealer Overdue Receipt", "create"),
			("Payment Entry", "create"),
		):
			with self.subTest(doctype=dt, permission=permission):
				self.assertFalse(frappe.has_permission(dt, permission))
		with self.assertRaises(frappe.PermissionError):
			overdues.create_overdue({}, "forbidden-create")
		with self.assertRaises(frappe.PermissionError):
			overdues.record_received_amount("unused", 1, "2026-11-30", "forbidden-receipt")

	def test_smart_dsr_role_alone_still_cannot_access_overdues(self):
		self.make_user("Smart DSR Administrator")
		self.assertFalse(frappe.get_doc("Page", "overdues").is_permitted())
		with self.assertRaises(frappe.PermissionError):
			overdues.require_access()
		boot = frappe._dict()
		add_access_to_boot(boot)
		self.assertFalse(boot.overdues_access)
