from unittest import TestCase
from unittest.mock import patch

import frappe

from srv_erp.selling.sales_order_admin import (
	ensure_approved_order_edit_role,
	sync_approved_order_profile_role,
	update_order_items,
)


class TestSalesOrderAdmin(TestCase):
	def setUp(self):
		translation = patch("srv_erp.selling.sales_order_admin._", side_effect=lambda value: value)
		translation.start()
		self.addCleanup(translation.stop)
		self.frappe_patch = patch("srv_erp.selling.sales_order_admin.frappe")
		self.api = self.frappe_patch.start()
		self.addCleanup(self.frappe_patch.stop)
		self.api.session.user = "Administrator"
		self.api.get_roles.return_value = []
		self.api.throw.side_effect = lambda message, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(message))
		self.api.PermissionError = frappe.PermissionError
		self.api.TimestampMismatchError = frappe.TimestampMismatchError
		self.api.parse_json.side_effect = lambda rows: rows
		self.api.as_json.side_effect = frappe.as_json
		self.doc = self.api.get_doc.return_value
		self.doc.docstatus = 1
		self.doc.modified = "2026-12-14 10:00:00"
		self.doc.brand_filter = "OLD"
		self.doc.items = [frappe._dict(name="row-1", item_code="OLD-ITEM")]
		self.core_patch = patch("erpnext.controllers.accounts_controller.update_child_qty_rate")
		self.core = self.core_patch.start()
		self.addCleanup(self.core_patch.stop)
		self.brand_patch = patch("srv_erp.selling.sales_order_admin.validate_sales_order_item_brand", return_value={"allowed": True})
		self.brand_patch.start()
		self.addCleanup(self.brand_patch.stop)

	def update(self, **kwargs):
		args = dict(name="SO-1", brand="NEW", modified=str(self.doc.modified),
			items=[dict(docname="row-1", item_code="NEW-ITEM", qty=2, rate=100)])
		args.update(kwargs)
		return update_order_items.__wrapped__(**args)

	def test_non_administrator_is_denied_before_loading_order(self):
		self.api.session.user = "sales@example.com"
		with self.assertRaises(frappe.PermissionError):
			self.update()
		self.api.get_doc.assert_not_called()

	def test_replacement_uses_standard_delete_and_insert_checks(self):
		self.update()
		rows = frappe.parse_json(self.core.call_args.args[1])
		self.assertIsNone(rows[0]["docname"])
		self.assertEqual(rows[0]["item_code"], "NEW-ITEM")
		self.doc.db_set.assert_called_once_with("brand_filter", "NEW", update_modified=False)

	def test_role_holder_can_edit_approved_order(self):
		self.api.session.user = "editor@example.com"
		self.api.get_roles.return_value = ["edit approved order"]
		self.update()
		self.doc.check_permission.assert_called_once_with("write")
		self.core.assert_called_once()

	def test_profile_role_grant_is_synchronized_without_background_worker(self):
		self.api.get_all.return_value = ["editor@example.com"]
		self.api.db.exists.return_value = False
		profile = frappe._dict(name="Editor Profile", roles=[frappe._dict(role="edit approved order")])
		sync_approved_order_profile_role(profile)
		self.api.get_doc.assert_called_once_with("User", "editor@example.com")
		self.api.get_doc.return_value.save.assert_called_once_with(ignore_permissions=True)

	def test_profile_role_revocation_is_synchronized(self):
		self.api.get_all.return_value = ["editor@example.com"]
		self.api.db.exists.return_value = True
		sync_approved_order_profile_role(frappe._dict(name="Editor Profile", roles=[]))
		self.api.get_doc.return_value.save.assert_called_once_with(ignore_permissions=True)

	def test_profile_role_sync_does_not_resave_matching_users(self):
		self.api.get_all.return_value = ["editor@example.com"]
		self.api.db.exists.return_value = False
		sync_approved_order_profile_role(frappe._dict(name="Editor Profile", roles=[]))
		self.api.get_doc.assert_not_called()

	@patch("frappe.permissions.update_permission_property")
	@patch("frappe.permissions.add_permission")
	def test_existing_role_setup_is_idempotent_and_does_not_grant_submit(self, add_permission, update_permission):
		self.api.db.exists.return_value = True
		ensure_approved_order_edit_role()
		add_permission.assert_not_called()
		self.api.get_doc.assert_not_called()
		self.assertEqual([call.args[3] for call in update_permission.call_args_list], ["read", "write", "create"])

	def test_unchanged_item_retains_its_row(self):
		self.update(items=[dict(docname="row-1", item_code="OLD-ITEM", qty=3, rate=100)])
		self.assertEqual(frappe.parse_json(self.core.call_args.args[1])[0]["docname"], "row-1")

	def test_foreign_row_is_rejected_before_mutation(self):
		with self.assertRaises(frappe.ValidationError):
			self.update(items=[dict(docname="other-order-row", item_code="NEW-ITEM")])
		self.doc.db_set.assert_not_called()
		self.core.assert_not_called()

	def test_stale_dialog_is_rejected_before_mutation(self):
		with self.assertRaises(frappe.TimestampMismatchError):
			self.update(modified="old timestamp")
		self.doc.db_set.assert_not_called()

	def test_cancelled_order_cannot_be_edited(self):
		self.doc.docstatus = 2
		with self.assertRaises(frappe.ValidationError):
			self.update()
		self.core.assert_not_called()

	def test_mismatched_brand_is_rejected_before_mutation(self):
		with patch("srv_erp.selling.sales_order_admin.validate_sales_order_item_brand", return_value={"allowed": False}):
			with self.assertRaises(frappe.ValidationError):
				self.update()
		self.doc.db_set.assert_not_called()
		self.core.assert_not_called()
