import json
from unittest import TestCase
from unittest.mock import patch

import frappe

from srv_erp.selling.sales_order_autosave import REVIEW_FIELD, save_draft


class TestSalesOrderDraftHandoff(TestCase):
	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	@patch("srv_erp.selling.sales_order_item_approval.user_has_sales_order_submitter_role", return_value=True)
	def test_submit_for_review_only_saves_pending_draft(self, submitter, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		api.response = {"docs": [{"docstatus": 0, "workflow_state": "Pending", REVIEW_FIELD: 1}]}
		result = save_draft(json.dumps({
			"doctype": "Sales Order", "docstatus": 0, "workflow_state": "Pending",
			"customer": "Latest customer", "brand_filter": "OEM",
			"custom_sales_order_item_approved": 0,
		}), "1")
		payload, action = savedocs.call_args.args
		payload = json.loads(payload)
		self.assertEqual(action, "Save")
		self.assertEqual(payload["docstatus"], 0)
		self.assertEqual(payload["workflow_state"], "Pending")
		self.assertEqual(payload["custom_sales_order_item_approved"], 0)
		self.assertEqual(payload[REVIEW_FIELD], 1)
		self.assertEqual(payload["customer"], "Latest customer")
		self.assertEqual(result["docs"][0][REVIEW_FIELD], 1)

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	@patch("srv_erp.selling.sales_order_item_approval.user_has_sales_order_submitter_role", return_value=False)
	def test_other_roles_cannot_send_non_srv_order_for_review(self, submitter, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.throw.side_effect = frappe.PermissionError
		with self.assertRaises(frappe.PermissionError):
			save_draft(json.dumps({
				"doctype": "Sales Order", "docstatus": 0, "workflow_state": "Pending",
				"brand_filter": "OEM",
			}), "1")
		savedocs.assert_not_called()

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_autosave_does_not_send_order_for_review(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		api.response = {}
		save_draft('{"doctype": "Sales Order", "docstatus": 0}', "0")
		self.assertEqual(json.loads(savedocs.call_args.args[0])[REVIEW_FIELD], 0)

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_reject_invalid_handoffs(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.throw.side_effect = frappe.ValidationError
		for doctype, status, state in (
			("Sales Order", 1, "Approved"),
			("Sales Invoice", 0, "Pending"),
			("Sales Order", 0, "Rejected"),
		):
			with self.subTest(doctype=doctype, status=status, state=state):
				with self.assertRaises(frappe.ValidationError):
					save_draft(json.dumps({"doctype": doctype, "docstatus": status, "workflow_state": state}), 1)
		savedocs.assert_not_called()

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_tag_only_saved_order_realtime_echo(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		own = {"doctype": "Sales Order", "name": "SO-1", "modified": "new"}
		other = {"doctype": "Sales Order", "name": "SO-2"}
		invoice = {"doctype": "Sales Invoice", "name": "SO-1"}
		api.local._realtime_log = [
			["doc_update", own, "doc:Sales Order/SO-1"],
			["doc_update", other, "doc:Sales Order/SO-2"],
			["doc_update", invoice, "doc:Sales Invoice/SO-1"],
			["list_update", {"doctype": "Sales Order"}, "doctype:Sales Order"],
		]
		api.response = {"docs": [{"name": "SO-1", "docstatus": 0}]}
		save_draft('{"doctype": "Sales Order", "name": "SO-1", "docstatus": 0}', origin="browser-1")
		self.assertEqual(own["srv_autosave_origin"], "browser-1")
		self.assertNotIn("srv_autosave_origin", other)
		self.assertNotIn("srv_autosave_origin", invoice)
		self.assertEqual(len(api.local._realtime_log), 4, "Keep broadcasts for other browsers and lists")

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_background_save_resets_previous_handoff(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		api.response = {}
		save_draft(json.dumps({"doctype": "Sales Order", "docstatus": 0, REVIEW_FIELD: 1}), "0")
		self.assertEqual(json.loads(savedocs.call_args.args[0])[REVIEW_FIELD], 0)

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_return_temporary_child_ids_for_background_merge(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		api.response = {"docs": [{"name": "SO-1", "items": [
			{"doctype": "Sales Order Item", "name": "persisted-1", "idx": 1},
			{"doctype": "Sales Order Item", "name": "persisted-2", "idx": 2},
		]}]}
		result = save_draft(json.dumps({"doctype": "Sales Order", "docstatus": 0, "items": [
			{"doctype": "Sales Order Item", "name": "persisted-1", "idx": 1},
			{"doctype": "Sales Order Item", "name": "new-item-2", "idx": 2, "__islocal": 1},
		]}))
		rows = result["docs"][0]["items"]
		self.assertNotIn("localname", rows[0])
		self.assertEqual(rows[1]["localname"], "new-item-2")
		self.assertEqual(rows[1]["name"], "persisted-2")

	@patch("srv_erp.selling.sales_order_autosave.savedocs")
	@patch("srv_erp.selling.sales_order_autosave.frappe")
	def test_recover_empty_creation_without_bypassing_timestamp_check(self, api, savedocs):
		api.parse_json.side_effect = json.loads
		api.local.message_log = []
		api.response = {}
		api.db.get_value.return_value = "2026-12-01 10:00:00"
		save_draft(json.dumps({"doctype": "Sales Order", "docstatus": 0,
			"name": "SO-1", "creation": "", "modified": "client-version"}))
		payload = json.loads(savedocs.call_args.args[0])
		self.assertEqual(payload["creation"], "2026-12-01 10:00:00")
		self.assertEqual(payload["modified"], "client-version")
