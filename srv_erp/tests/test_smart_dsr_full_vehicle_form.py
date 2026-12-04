"""Full administrator vehicle fields must persist on create, edit and inline allocation."""

import unittest

import frappe
from frappe.utils import getdate

from srv_erp.smart_dsr import admin


class TestFullVehicleForm(unittest.TestCase):
	def setUp(self):
		self.original_user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("full_vehicle_form")
		self.user = None
		self.addCleanup(self.cleanup)
		if not frappe.db.exists("Role Profile", "Sales"):
			frappe.get_doc(
				dict(doctype="Role Profile", role_profile="Sales", roles=[{"role": "Smart DSR"}])
			).insert(ignore_permissions=True)
		self.user = "full-vehicle-test-" + frappe.generate_hash(length=10) + "@example.invalid"
		frappe.get_doc(
			dict(
				doctype="User",
				email=self.user,
				first_name="Full Vehicle Test",
				enabled=1,
				user_type="System User",
				role_profile_name="Sales",
				send_welcome_email=0,
			)
		).insert(ignore_permissions=True)
		for number in range(9000, 9999):
			self.registration = "PB31AZ" + str(number)
			if not frappe.db.exists("DSR Vehicle", self.registration):
				break

	def cleanup(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="full_vehicle_form")
		if self.user:
			frappe.clear_cache(user=self.user)
		frappe.set_user(self.original_user)

	def values(self):
		return dict(
			registration_number=self.registration,
			allocated_to=self.user,
			status="Active",
			fuel_type="Diesel",
			insurance_available=1,
			puc_available=1,
			rc_available=1,
			fastag_available=1,
			insurance_expiry="2099-12-31",
			puc_expiry="2099-11-30",
			rc_expiry="2099-10-31",
		)

	def test_full_vehicle_create_and_edit_persist_details(self):
		values = self.values()
		admin.manage_vehicle(values, request_key="full-create:" + self.registration)
		doc = frappe.get_doc("DSR Vehicle", self.registration)
		self.assertEqual(doc.fuel_type, "Diesel")
		self.assertEqual(doc.allocated_to, self.user)
		self.assertTrue(
			all(
				doc.get(field)
				for field in ("insurance_available", "puc_available", "rc_available", "fastag_available")
			)
		)
		self.assertEqual(doc.puc_expiry, getdate("2099-11-30"))
		values.update(fuel_type="CNG", puc_available=0, puc_expiry="2100-01-01", status="Inactive")
		admin.manage_vehicle(values, name=doc.name, request_key="full-edit:" + self.registration)
		doc.reload()
		self.assertEqual(doc.fuel_type, "CNG")
		self.assertEqual(doc.puc_available, 0)
		self.assertEqual(doc.puc_expiry, getdate("2100-01-01"))
		self.assertEqual(doc.status, "Inactive")

	def test_inline_add_and_allocate_persists_full_details(self):
		admin.add_allocated_vehicle(
			self.user, self.registration, "full-inline:" + self.registration, values=self.values()
		)
		doc = frappe.get_doc("DSR Vehicle", self.registration)
		self.assertEqual(doc.fuel_type, "Diesel")
		self.assertEqual(doc.allocated_to, self.user)
		self.assertEqual(doc.insurance_expiry, getdate("2099-12-31"))
		self.assertEqual(doc.fastag_available, 1)

	def test_new_full_vehicle_requires_document_confirmations(self):
		values = self.values()
		values["fastag_available"] = 0
		with self.assertRaisesRegex(frappe.ValidationError, "Tick Insurance, PUC, RC and FASTag"):
			admin.manage_vehicle(values, request_key="full-invalid:" + self.registration)
		self.assertFalse(frappe.db.exists("DSR Vehicle", self.registration))
