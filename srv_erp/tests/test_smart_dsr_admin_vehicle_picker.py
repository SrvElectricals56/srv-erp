"""Rollback checks for allocated number selection, minimal add and live detail metadata."""

import unittest
from unittest.mock import patch

import frappe
from frappe.utils import getdate, now_datetime

from srv_erp.smart_dsr import admin, admin_vehicle, api


class TestAdminVehiclePicker(unittest.TestCase):
	def setUp(self):
		self.user = frappe.session.user
		frappe.set_user("Administrator")
		frappe.db.savepoint("admin_vehicle_picker")
		self.addCleanup(self.cleanup)

	def cleanup(self):
		frappe.db.rollback(save_point="admin_vehicle_picker")
		frappe.set_user(self.user)

	def registration(self):
		for number in range(8000, 9000):
			registration = "PB31AZ" + str(number)
			if not frappe.db.exists("DSR Vehicle", registration):
				return registration
		raise AssertionError("No test registration available")

	def test_number_only_add_allocates_without_fabricating_documents_or_fuel(self):
		registration = self.registration()
		with patch.object(admin_vehicle, "options", return_value=[]):
			result = admin.add_allocated_vehicle("Administrator", registration, "add-picker:" + registration)
		row = frappe.get_doc("DSR Vehicle", registration)
		self.assertEqual(row.allocated_to, "Administrator")
		self.assertFalse(row.fuel_type)
		self.assertFalse(row.puc_available)
		self.assertFalse(row.fastag_available)
		self.assertTrue(result["audit"])
		self.assertIn(
			registration, [v.registration_number for v in admin.allocated_vehicles("Administrator")]
		)

	def test_selecting_unallocated_vehicle_is_rejected(self):
		registration = self.registration()
		api.insert(
			"DSR Vehicle",
			added_by="Administrator",
			created_date=now_datetime(),
			registration_number=registration,
			status="Active",
		)
		with self.assertRaises(frappe.PermissionError):
			admin_vehicle.validate_selection("Administrator", registration)

	def test_existing_unallocated_vehicle_can_be_allocated_without_resetting_metadata(self):
		registration = self.registration()
		api.insert(
			"DSR Vehicle",
			added_by="Administrator",
			created_date=now_datetime(),
			registration_number=registration,
			status="Active",
			fuel_type="Diesel",
			puc_available=1,
		)
		with patch.object(admin_vehicle, "options", return_value=[]):
			admin.add_allocated_vehicle("Administrator", registration, "allocate-picker:" + registration)
		row = frappe.get_doc("DSR Vehicle", registration)
		self.assertEqual(row.allocated_to, "Administrator")
		self.assertEqual(row.fuel_type, "Diesel")
		self.assertEqual(row.puc_available, 1)

	def test_live_legacy_list_and_details_include_editable_date_metadata(self):
		doc = frappe.get_doc(dict(doctype="DSR", date=getdate(), start_reading=0, end_reading=0))
		doc.insert(
			ignore_permissions=True,
			ignore_mandatory=True,
			set_name="picker-dsr-" + frappe.generate_hash(length=12),
		)
		data = admin.details("dsrs", doc.name)
		self.assertTrue(
			any(
				field["fieldname"] == "date" and field["fieldtype"] == "Date"
				for field in data["editable_fields"]
			)
		)
		# The list must not try to look up the metadata of an undefined row.
		admin.list_records("dsrs", {"account": "Administrator", "all_dates": True})

	def test_duty_edit_uses_allocated_numbers_and_hides_vehicle_document_fields(self):
		registration = self.registration()
		api.insert(
			"DSR Vehicle",
			added_by="Administrator",
			created_date=now_datetime(),
			registration_number=registration,
			allocated_to="Administrator",
			status="Active",
		)
		doc = api.insert(
			"DSR Duty Session",
			account="Administrator",
			work_date=getdate(),
			started_at=now_datetime(),
			status="Closed",
			daily_key=frappe.generate_hash(length=24),
		)
		admin.correct_metadata(
			"duties",
			doc.name,
			{"vehicle_number": registration},
			"Select allocated vehicle",
			"select-picker:" + registration,
		)
		doc.reload()
		self.assertEqual(doc.vehicle_number, registration)
		from srv_erp.smart_dsr.admin_override import fields

		self.assertFalse({field["fieldname"] for field in fields(doc)} & admin_vehicle.HIDDEN_FIELDS)
