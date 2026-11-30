"""Administrator overrides require no device evidence or completion inputs."""

import unittest
from unittest.mock import Mock, patch

import frappe
from frappe.utils import now_datetime

from srv_erp.smart_dsr import admin, admin_override, admin_permissions, api


class TestDutyOverride(unittest.TestCase):
	def doc(self, **values):
		row = Mock()
		row.name = "duty"
		row.account = "sales@example.invalid"
		row.status = "Active"
		row.started_at = now_datetime()
		row.ended_at = None
		row.gps_exception = ""
		row.as_dict.return_value = {"name": "duty"}
		for key, value in values.items():
			setattr(row, key, value)
		return row

	def test_off_without_evidence_or_pending_completion(self):
		doc = self.doc()
		with (
			patch.object(admin_override, "require_duty_override"),
			patch.object(api, "save") as save,
			patch.object(api, "cash_balance", return_value=42),
			patch.object(api, "event"),
			patch.object(admin, "audit", return_value=frappe._dict()),
			patch.object(frappe, "get_all", side_effect=AssertionError("No evidence prerequisite")),
			patch.object(api, "valid_photo", side_effect=AssertionError("No photo prerequisite")),
		):
			admin_override.transition(doc, "Closed", "off-key", "Admin duty OFF")
			self.assertEqual(doc.status, "Closed")
			self.assertEqual(doc.closing_balance, 42)
			self.assertIsNotNone(doc.ended_at)
			self.assertIn("missing details were not required", doc.gps_exception)
			save.assert_called_once_with(doc)

	def test_historical_finalized_no_visit_duty_can_resume(self):
		doc = self.doc(status="Finalized", no_visit_duty=1, work_date="2020-01-01")
		with (
			patch.object(admin_override, "require_duty_override"),
			patch.object(frappe.db, "exists", return_value=False),
			patch.object(api, "save"),
			patch.object(api, "event"),
			patch.object(api, "cash_balance", return_value=42),
			patch.object(admin, "audit", return_value=frappe._dict()),
		):
			admin_override.transition(doc, "Active", "on-key", "Admin duty ON")
			self.assertEqual(doc.status, "Active")
			self.assertEqual(doc.no_visit_duty, 0)
			self.assertIsNone(doc.ended_at)

	def test_other_active_duty_still_prevents_duplicate(self):
		with (
			patch.object(admin_override, "require_duty_override"),
			patch.object(frappe.db, "exists", return_value=True),
		):
			with self.assertRaises(frappe.ValidationError):
				admin_override.transition(self.doc(), "Active", "key", "Admin duty ON")

	def test_optional_provided_details_are_applied(self):
		with (
			patch.object(admin_override, "require_duty_override"),
			patch("srv_erp.smart_dsr.admin_duty_resolution.apply") as apply,
			patch.object(api, "save"),
			patch.object(api, "event"),
			patch.object(api, "cash_balance", return_value=0),
			patch.object(admin, "audit", return_value=frappe._dict()),
		):
			values = {"breaks": [{"name": "break", "ended_at": "2026-11-30 10:00:00"}]}
			doc = self.doc()
			admin_override.transition(doc, "Closed", "key", "Admin duty OFF", values)
			apply.assert_called_once_with(doc, values, "key")

	def test_sales_manager_panel_admin_can_override(self):
		with (
			patch.object(admin_permissions, "is_enabled_user", return_value=True),
			patch.object(frappe, "get_roles", return_value=["Sales Manager"]),
			patch.object(frappe.db, "get_value", return_value="Sales Manager"),
		):
			self.assertTrue(admin_permissions.can_override_duty("manager@example.invalid"))

	def test_off_endpoint_dispatches_override_before_legacy_requirements(self):
		doc = self.doc()
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "can_override_duty", return_value=True),
			patch.object(admin, "locked_record", return_value=doc),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin_override, "transition", return_value={"outcome": "Applied"}) as transition,
		):
			self.assertEqual(admin.change_duty_status("duty", "Closed", "key")["outcome"], "Applied")
			transition.assert_called_once()

	def test_finalized_duty_edit_routes_to_override(self):
		doc = self.doc(status="Finalized")
		with (
			patch.object(admin, "require_admin"),
			patch.object(admin, "can_override_duty", return_value=True),
			patch.object(admin, "locked_record", return_value=doc),
			patch.object(admin, "prior", return_value=None),
			patch.object(admin_override, "edit", return_value={"outcome": "Applied"}) as edit,
		):
			changes = {"odometer_end": 1234, "ended_at": "2026-11-30 10:00:00"}
			self.assertEqual(
				admin.correct_metadata("duties", "duty", changes, "Admin edit", "key")["outcome"], "Applied"
			)
			edit.assert_called_once_with(doc, changes, "Admin edit", "key")

	def test_new_duty_needs_no_vehicle_gps_documents_or_opening_setup(self):
		doc = self.doc()
		doc.work_date = "2026-11-30"
		report = Mock()
		report.name = "report"
		report.flags = frappe._dict()
		with (
			patch.object(admin_permissions, "require_duty_override"),
			patch.object(admin_permissions, "is_enabled_user", return_value=True),
			patch.object(admin, "require_visible_account"),
			patch.object(admin, "prior", return_value=None),
			patch.object(frappe.db, "sql"),
			patch.object(frappe.db, "exists", return_value=False),
			patch("srv_erp.smart_dsr.cash_allocations.latest_duty", return_value=None),
			patch("srv_erp.smart_dsr.cash_allocations.initial_opening", return_value=None),
			patch("srv_erp.smart_dsr.cash_allocations.next_opening", return_value=0),
			patch.object(api, "insert", return_value=doc) as insert,
			patch.object(api, "ledger"),
			patch.object(api, "save"),
			patch.object(api, "event"),
			patch.object(frappe, "get_doc", return_value=report),
			patch.object(admin, "audit", return_value=frappe._dict()),
		):
			admin.start_duty(account="sales@example.invalid", request_key="new-duty")
			values = insert.call_args.kwargs
			self.assertEqual(values["vehicle_number"], "")
			self.assertEqual(values["opening_balance"], 0)
			self.assertEqual(values["odometer_required"], 0)
			self.assertIn("No opening cash was configured", values["gps_exception"])
			report.insert.assert_called_once()

	def test_finalized_edit_saves_without_photos_and_updates_parent_report(self):
		doc = frappe._dict(
			name="duty",
			work_date="2026-11-30",
			status="Finalized",
			dsr="report",
			started_at=None,
			ended_at=None,
			vehicle_number="",
			odometer_end=None,
		)
		doc.meta = Mock()
		doc.meta.get_field.return_value = frappe._dict(fieldtype="Float", label="Ending meter")
		doc.set = lambda key, value: doc.update({key: value})
		report = Mock(flags=frappe._dict())
		with (
			patch.object(admin_override, "require_duty_override"),
			patch.object(api, "save") as save,
			patch.object(frappe, "get_doc", return_value=report),
			patch.object(admin, "audit", return_value=frappe._dict()),
		):
			admin_override.edit(doc, {"odometer_end": "1234"}, "Admin edit", "edit-key")
			self.assertEqual(doc.odometer_end, 1234)
			save.assert_called_once_with(doc)
			report.save.assert_called_once_with(ignore_permissions=True)
			self.assertTrue(report.flags.ignore_validate_update_after_submit)

	def test_salesperson_without_panel_profile_cannot_override(self):
		with (
			patch.object(admin_permissions, "is_enabled_user", return_value=True),
			patch.object(frappe, "get_roles", return_value=["Sales Person"]),
			patch.object(frappe.db, "get_value", return_value="Sales"),
		):
			self.assertFalse(admin_permissions.can_override_duty("salesperson@example.invalid"))
