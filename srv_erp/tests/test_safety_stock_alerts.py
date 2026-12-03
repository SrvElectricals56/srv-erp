import json

import frappe
from erpnext.controllers.item_variant import create_variant
from erpnext.stock.doctype.item.test_item import make_item
from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from srv_erp import hooks
from srv_erp.item.variant_field_sync import ensure_safety_stock_variant_independent
from srv_erp.stock.safety_stock_alerts import (
	NOTIFICATION_TYPE_EMPTY,
	NOTIFICATION_TYPE_LOW,
	STOCK_ENTRY_ROUTE,
	check_safety_stock_levels,
	trigger_safety_stock_check,
)
from srv_erp.workspace import ALERTS_SECTION_ID, ALERTS_SPACER_ID, ensure_home_workspace_shortcuts


class TestSafetyStockAlerts(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.company = frappe.defaults.get_global_default("company") or frappe.get_all(
			"Company", pluck="name", limit=1
		)[0]
		self.warehouse = self._get_or_create_warehouse()
		self.item_code = "_Test Safety Stock Alert Item"
		self.template_code = "_Test Safety Stock Template"
		self.attribute = "_Test Safety Stock Size"
		self.item_group = "_Test Safety Stock Group"
		self._ensure_item_group()
		self._ensure_attribute()
		self._cleanup()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._cleanup()
		super().tearDown()

	def _ensure_item_group(self):
		if not frappe.db.exists("Item Group", self.item_group):
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": self.item_group,
					"parent_item_group": "All Item Groups",
					"is_group": 0,
				}
			).insert()

	def _ensure_attribute(self):
		if not frappe.db.exists("Item Attribute", self.attribute):
			doc = frappe.get_doc({"doctype": "Item Attribute", "attribute_name": self.attribute})
			doc.append(
				"item_attribute_values",
				{"attribute_value": "Small", "abbr": "SM"},
			)
			doc.save()

	def _get_or_create_warehouse(self):
		existing = frappe.get_all(
			"Warehouse",
			filters={"company": self.company, "is_group": 0, "disabled": 0},
			pluck="name",
			limit=1,
		)
		if existing:
			return existing[0]
		doc = frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": "_Test Safety Stock Warehouse",
				"company": self.company,
			}
		).insert()
		return doc.name

	def _cleanup(self):
		items = [self.item_code] + frappe.get_all(
			"Item", filters={"variant_of": self.template_code}, pluck="name"
		)
		for code in items:
			alert_names = frappe.get_all(
				"Safety Stock Alert", filters={"item_code": code}, pluck="name"
			)
			if alert_names:
				frappe.db.delete(
					"Notification Log",
					{"document_type": "Safety Stock Alert", "document_name": ("in", alert_names)},
				)
			for alert in alert_names:
				frappe.delete_doc("Safety Stock Alert", alert, force=1)
			for se in frappe.get_all("Stock Entry Detail", filters={"item_code": code}, pluck="parent"):
				doc = frappe.get_doc("Stock Entry", se)
				if doc.docstatus == 1:
					doc.cancel()
				frappe.delete_doc("Stock Entry", se, force=1)
			frappe.db.delete("Bin", {"item_code": code})
			frappe.delete_doc_if_exists("Item", code, force=1)
		frappe.delete_doc_if_exists("Item", self.template_code, force=1)

	def test_cron_hook_registered_for_midnight_ist(self):
		cron_jobs = hooks.scheduler_events.get("cron", {}).get("0 0 * * *", [])
		self.assertIn("srv_erp.stock.safety_stock_alerts.check_safety_stock_levels", cron_jobs)

	def test_home_workspace_alerts_section_has_low_balance_shortcut(self):
		ensure_home_workspace_shortcuts()
		workspace = frappe.get_doc("Workspace", "Home")
		self.assertIsNone(next((row for row in workspace.shortcuts if row.label == "Notifications"), None))
		shortcut = next((row for row in workspace.shortcuts if row.label == "Low Balance"), None)
		self.assertIsNotNone(shortcut)
		self.assertEqual(shortcut.type, "DocType")
		self.assertEqual(shortcut.link_to, "Safety Stock Alert")
		self.assertEqual(shortcut.doc_view, "List")

		content = json.loads(workspace.content)
		master_spacer_idx = next(
			i for i, b in enumerate(content) if b.get("id") == "srv-home-spacer-1"
		)
		alerts_header_idx = next(
			i for i, b in enumerate(content) if b.get("id") == ALERTS_SECTION_ID
		)
		alerts_spacer_idx = next(
			i for i, b in enumerate(content) if b.get("id") == ALERTS_SPACER_ID
		)
		notif_indices = [
			i
			for i, b in enumerate(content)
			if b.get("type") == "shortcut" and b.get("data", {}).get("shortcut_name") == "Low Balance"
		]
		self.assertEqual(len(notif_indices), 1)
		self.assertGreater(notif_indices[0], master_spacer_idx)
		self.assertGreater(notif_indices[0], alerts_header_idx)
		self.assertLess(notif_indices[0], alerts_spacer_idx)

	def test_home_workspace_has_item_cost_analysis_report_shortcut(self):
		ensure_home_workspace_shortcuts()
		workspace = frappe.get_doc("Workspace", "Home")

		shortcut = next(
			(row for row in workspace.shortcuts if row.label == "Item Cost Analysis"),
			None,
		)

		self.assertIsNotNone(shortcut)
		self.assertEqual(shortcut.type, "Report")
		self.assertEqual(shortcut.link_to, "Item Cost Analysis")

	def test_list_view_shows_only_requested_columns(self):
		meta = frappe.get_meta("Safety Stock Alert")
		self.assertEqual(meta.title_field, "item_name")
		list_fields = {df.fieldname for df in meta.fields if df.in_list_view}
		self.assertEqual(list_fields, {"status", "alert_date", "item_name", "current_stock"})

	def test_cron_deletes_alerts_older_than_48_hours_keeping_today_and_yesterday(self):
		make_item(self.item_code, properties={"is_stock_item": 1, "safety_stock": 10})
		today = nowdate()
		yesterday = add_days(today, -1)
		two_days_ago = add_days(today, -2)

		old_doc = frappe.get_doc(
			{
				"doctype": "Safety Stock Alert",
				"alert_key": f"{two_days_ago}:{self.company}:{self.item_code}",
				"notification_type": NOTIFICATION_TYPE_EMPTY,
				"alert_date": two_days_ago,
				"checked_at": f"{two_days_ago} 00:00:00",
				"company": self.company,
				"status": "Open",
				"item_code": self.item_code,
				"current_stock": 0,
				"safety_stock": 10,
			}
		).insert(ignore_permissions=True)

		yesterday_doc = frappe.get_doc(
			{
				"doctype": "Safety Stock Alert",
				"alert_key": f"{yesterday}:{self.company}:{self.item_code}",
				"notification_type": NOTIFICATION_TYPE_EMPTY,
				"alert_date": yesterday,
				"checked_at": f"{yesterday} 00:00:00",
				"company": self.company,
				"status": "Open",
				"item_code": self.item_code,
				"current_stock": 0,
				"safety_stock": 10,
			}
		).insert(ignore_permissions=True)

		summary = check_safety_stock_levels(company=self.company, item_code=self.item_code)
		self.assertEqual(summary["alerts_deleted"], 1)
		self.assertFalse(frappe.db.exists("Safety Stock Alert", old_doc.name))
		self.assertTrue(frappe.db.exists("Safety Stock Alert", yesterday_doc.name))
		self.assertTrue(
			frappe.db.exists(
				"Safety Stock Alert",
				{"alert_key": f"{today}:{self.company}:{self.item_code}"},
			)
		)

	def test_variant_safety_stock_is_independent_from_template(self):
		frappe.db.set_single_value("Masters Settings", "enforce_variant_approval", 0)
		frappe.clear_document_cache("Masters Settings", "Masters Settings")
		ensure_safety_stock_variant_independent()

		template = make_item(
			self.template_code,
			properties={
				"has_variants": 1,
				"variant_based_on": "Item Attribute",
				"item_group": self.item_group,
				"is_sales_item": 1,
				"is_stock_item": 1,
				"attributes": [{"attribute": self.attribute}],
			},
		)
		variant = create_variant(template.name, {self.attribute: "Small"})
		variant.safety_stock = 25
		variant.save()

		self.assertEqual(frappe.db.get_value("Item", variant.name, "safety_stock"), 25)

		template = frappe.get_doc("Item", template.name)
		template.safety_stock = 10
		template.is_sales_item = 0
		template.save()

		self.assertEqual(frappe.db.get_value("Item", variant.name, "safety_stock"), 25)
		self.assertEqual(frappe.db.get_value("Item", variant.name, "is_sales_item"), 0)

		result = check_safety_stock_levels(company=self.company, item_code=variant.name)
		self.assertEqual(result["alerts_created"], 1)
		self.assertEqual(result["alerts"][0]["item_code"], variant.name)
		self.assertEqual(result["alerts"][0]["notification_type"], NOTIFICATION_TYPE_EMPTY)
		self.assertEqual(result["alerts"][0]["safety_stock"], 25.0)
		template_check = check_safety_stock_levels(company=self.company, item_code=template.name)
		self.assertEqual(template_check["items_checked"], 0)

	def test_alert_created_updated_and_resolved_in_db(self):
		make_item(
			self.item_code,
			properties={
				"is_stock_item": 1,
				"safety_stock": 50,
			},
		)

		first_run = check_safety_stock_levels(company=self.company, item_code=self.item_code)
		self.assertEqual(first_run["alerts_created"], 1)
		self.assertEqual(first_run["alerts_updated"], 0)
		self.assertEqual(len(first_run["alerts"]), 1)

		alert_name = first_run["alerts"][0]["name"]
		alert_doc = frappe.get_doc("Safety Stock Alert", alert_name)
		self.assertEqual(alert_doc.status, "Open")
		self.assertEqual(alert_doc.notification_type, NOTIFICATION_TYPE_EMPTY)
		self.assertEqual(alert_doc.target_route, STOCK_ENTRY_ROUTE)
		self.assertEqual(alert_doc.current_stock, 0.0)
		self.assertEqual(alert_doc.safety_stock, 50.0)
		self.assertEqual(alert_doc.shortage_qty, 50.0)

		bell_log = frappe.db.get_value(
			"Notification Log",
			{"document_type": "Safety Stock Alert", "document_name": alert_name},
			["link", "subject"],
			as_dict=True,
		)
		self.assertIsNotNone(bell_log)
		self.assertEqual(bell_log.link, STOCK_ENTRY_ROUTE)

		# Stock between 1 and safety_stock sets notification_type to Low Safety Stock
		make_stock_entry(
			item_code=self.item_code,
			target=self.warehouse,
			qty=50,
			basic_rate=10,
			company=self.company,
		)
		second_run = check_safety_stock_levels(company=self.company, item_code=self.item_code)
		self.assertEqual(second_run["alerts_created"], 0)
		self.assertEqual(second_run["alerts_updated"], 1)
		alert_doc.reload()
		self.assertEqual(alert_doc.status, "Open")
		self.assertEqual(alert_doc.notification_type, NOTIFICATION_TYPE_LOW)
		self.assertEqual(alert_doc.current_stock, 50.0)
		self.assertEqual(alert_doc.shortage_qty, 0.0)

		# Additional inward stock above safety_stock resolves today's alert
		make_stock_entry(
			item_code=self.item_code,
			target=self.warehouse,
			qty=10,
			basic_rate=10,
			company=self.company,
		)
		third_run = check_safety_stock_levels(company=self.company, item_code=self.item_code)
		self.assertEqual(third_run["alerts_resolved"], 1)
		self.assertEqual(third_run["alerts"], [])
		alert_doc.reload()
		self.assertEqual(alert_doc.status, "Resolved")
		self.assertEqual(alert_doc.current_stock, 60.0)
		self.assertEqual(alert_doc.shortage_qty, 0.0)

	def test_postman_api_requires_permission_and_runs_check(self):
		make_item(self.item_code, properties={"is_stock_item": 1, "safety_stock": 10})

		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			trigger_safety_stock_check(company=self.company, item_code=self.item_code)

		frappe.set_user("Administrator")
		result = trigger_safety_stock_check(company=self.company, item_code=self.item_code)
		self.assertEqual(result["alerts_created"], 1)
		self.assertEqual(result["alerts"][0]["item_code"], self.item_code)
		self.assertEqual(result["alerts"][0]["notification_type"], NOTIFICATION_TYPE_EMPTY)
		self.assertEqual(result["alerts"][0]["target_route"], STOCK_ENTRY_ROUTE)
