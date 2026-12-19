import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from srv_erp.home_dashboard import (
	MAX_HOME_BOX_ITEMS,
	add_access_to_boot,
	can_view_home_dashboard,
	get_dispatch_notes,
	get_home_dashboard_data,
	get_incoming_stock,
	get_low_balance_items,
	get_pending_sales_orders,
)
from srv_erp.workspace import (
	HOME_DASHBOARD_ALLOWED_ROLES,
	HOME_DASHBOARD_BLOCK_ID,
	HOME_DASHBOARD_BLOCK_NAME,
	ensure_home_workspace_shortcuts,
)


class TestHomeDashboard(FrappeTestCase):
	def test_home_workspace_places_dashboard_block_at_top_and_is_idempotent(self):
		ensure_home_workspace_shortcuts()
		ensure_home_workspace_shortcuts()

		self.assertTrue(frappe.db.exists("Custom HTML Block", HOME_DASHBOARD_BLOCK_NAME))
		block_doc = frappe.get_doc("Custom HTML Block", HOME_DASHBOARD_BLOCK_NAME)
		self.assertEqual(int(block_doc.private or 0), 0)
		self.assertEqual([row.role for row in block_doc.roles], list(HOME_DASHBOARD_ALLOWED_ROLES))
		self.assertIn("srv-home-dashboard-root", block_doc.html)

		workspace = frappe.get_doc("Workspace", "Home")
		custom_block_rows = [
			row for row in workspace.custom_blocks if row.custom_block_name == HOME_DASHBOARD_BLOCK_NAME
		]
		self.assertEqual(len(custom_block_rows), 1)

		content = json.loads(workspace.content)
		self.assertEqual(content[0]["id"], HOME_DASHBOARD_BLOCK_ID)
		self.assertEqual(content[0]["type"], "custom_block")
		self.assertEqual(content[0]["data"]["custom_block_name"], HOME_DASHBOARD_BLOCK_NAME)
		self.assertEqual(content[0]["data"]["col"], 12)

		dashboard_blocks = [
			block
			for block in content
			if isinstance(block, dict)
			and (
				block.get("id") == HOME_DASHBOARD_BLOCK_ID
				or (
					block.get("type") == "custom_block"
					and block.get("data", {}).get("custom_block_name") == HOME_DASHBOARD_BLOCK_NAME
				)
			)
		]
		self.assertEqual(len(dashboard_blocks), 1)

	def test_dashboard_restricted_to_system_manager_and_administrator(self):
		self.assertTrue(can_view_home_dashboard("Administrator"))
		self.assertFalse(can_view_home_dashboard("Guest"))

		for roles, expected in [
			(["System Manager"], True),
			(["Administrator"], True),
			(["System Manager", "Sales Manager"], True),
			(["Sales Manager"], False),
			(["Stock Manager"], False),
			(["Stock User"], False),
			(["SRV Production Supervisor"], False),
			(["Sales User"], False),
		]:
			with (
				self.subTest(roles=roles),
				patch("srv_erp.home_dashboard.frappe.get_roles", return_value=roles),
			):
				self.assertEqual(can_view_home_dashboard("user@example.com"), expected)

		boot = frappe._dict()
		with patch("srv_erp.home_dashboard.can_view_home_dashboard", return_value=False):
			add_access_to_boot(boot)
			self.assertFalse(boot.home_dashboard_access)
			with self.assertRaises(frappe.PermissionError):
				get_home_dashboard_data()

		with patch("srv_erp.home_dashboard.can_view_home_dashboard", return_value=True):
			add_access_to_boot(boot)
			self.assertTrue(boot.home_dashboard_access)

	def test_pending_sales_orders_respects_read_permission(self):
		with (
			patch("srv_erp.home_dashboard.frappe.has_permission", return_value=False),
			patch("srv_erp.home_dashboard.frappe.get_list") as get_list,
		):
			result = get_home_dashboard_data()

		self.assertEqual(
			result,
			{
				"pending_sales_orders": {"allowed": False, "items": []},
				"low_balance_items": {"allowed": False, "items": []},
				"incoming_stock": {"allowed": False, "items": []},
				"dispatch": {"allowed": False, "items": []},
			},
		)
		get_list.assert_not_called()

	def test_pending_sales_orders_filters_limits_and_counts_items(self):
		mock_orders = [
			{
				"name": f"SO-00{i}",
				"customer": f"CUST-{i}",
				"customer_name": "" if i == 1 else f"Customer {i}",
				"transaction_date": "2026-12-01",
				"modified": "2026-12-01 10:00:00",
			}
			for i in range(1, 11)
		]
		mock_counts = [{"parent": f"SO-00{i}", "item_count": i} for i in range(1, 10)]

		with (
			patch("srv_erp.home_dashboard.frappe.has_permission", return_value=True),
			patch("srv_erp.home_dashboard.frappe.get_list", return_value=mock_orders) as get_list,
			patch("srv_erp.home_dashboard.frappe.db.sql", return_value=mock_counts) as db_sql,
		):
			payload = get_pending_sales_orders(limit=25)

		self.assertTrue(payload["allowed"])
		self.assertEqual(len(payload["items"]), MAX_HOME_BOX_ITEMS)
		self.assertEqual(payload["items"][0]["customer_name"], "CUST-1")
		self.assertEqual(payload["items"][0]["item_count"], 1)
		self.assertEqual(payload["items"][1]["customer_name"], "Customer 2")
		self.assertEqual(payload["items"][1]["item_count"], 2)
		self.assertEqual(payload["items"][9]["item_count"], 0)

		self.assertEqual(get_list.call_args.kwargs["limit_page_length"], MAX_HOME_BOX_ITEMS)
		self.assertEqual(
			get_list.call_args.kwargs["filters"],
			[
				["Sales Order", "workflow_state", "=", "Pending"],
				["Sales Order", "docstatus", "!=", 2],
				["Sales Order", "status", "not in", ["Closed", "Cancelled", "On Hold"]],
			],
		)
		db_sql.assert_called_once()

	def test_low_balance_items_filters_by_today_and_limits_to_10(self):
		mock_alerts = [
			{
				"name": f"SSA-000{i}",
				"item_code": f"ITEM-{i}",
				"item_name": "" if i == 1 else f"Item {i}",
				"stock_uom": "Nos",
				"current_stock": 0.0 if i <= 2 else float(i),
				"safety_stock": 10.0,
				"notification_type": "Stock Empty Alarm" if i <= 2 else "Low Safety Stock",
			}
			for i in range(1, 11)
		]

		with (
			patch("srv_erp.home_dashboard.frappe.has_permission", return_value=True),
			patch("srv_erp.home_dashboard.nowdate", return_value="2026-12-04"),
			patch("srv_erp.home_dashboard.frappe.get_list", return_value=mock_alerts) as get_list,
		):
			payload = get_low_balance_items(limit=50)

		self.assertTrue(payload["allowed"])
		self.assertEqual(len(payload["items"]), MAX_HOME_BOX_ITEMS)
		self.assertEqual(payload["items"][0]["item_name"], "ITEM-1")
		self.assertEqual(payload["items"][0]["current_stock"], 0.0)
		self.assertEqual(payload["items"][1]["item_name"], "Item 2")

		self.assertEqual(get_list.call_args.kwargs["limit_page_length"], MAX_HOME_BOX_ITEMS)
		self.assertEqual(
			get_list.call_args.kwargs["filters"],
			{"alert_date": "2026-12-04", "status": "Open"},
		)

	def test_incoming_stock_aggregates_by_parent_item_group(self):
		mock_entries = [
			{"item_code": "FB-4", "actual_qty": 20.0, "stock_uom": "PC"},
			{"item_code": "FB-3", "actual_qty": 30.0, "stock_uom": "PC"},
			{"item_code": "VENTO-1", "actual_qty": 15.0, "stock_uom": "PC"},
			*[
				{"item_code": f"EXTRA-{i}", "actual_qty": float(i), "stock_uom": "PC"}
				for i in range(1, 12)
			],
		]
		mock_items = [
			{"name": "FB-4", "item_group": 'Fan Box 4" Range'},
			{"name": "FB-3", "item_group": 'Fan Box 2.5" & 3" Range'},
			{"name": "VENTO-1", "item_group": "Ventoguard"},
			*[{"name": f"EXTRA-{i}", "item_group": f"Group {i}"} for i in range(1, 12)],
		]
		mock_groups = [
			{"name": 'Fan Box 4" Range', "parent_item_group": "Fan Box"},
			{"name": 'Fan Box 2.5" & 3" Range', "parent_item_group": "Fan Box"},
			{"name": "Ventoguard", "parent_item_group": "All Item Groups"},
			*[{"name": f"Group {i}", "parent_item_group": "All Item Groups"} for i in range(1, 12)],
		]

		with (
			patch("srv_erp.home_dashboard.frappe.has_permission", return_value=True),
			patch("srv_erp.home_dashboard.nowdate", return_value="2026-12-04"),
			patch("srv_erp.home_dashboard.frappe.get_list", return_value=mock_entries) as get_list,
			patch(
				"srv_erp.home_dashboard.frappe.get_all",
				side_effect=[mock_items, mock_groups],
			),
		):
			payload = get_incoming_stock(limit=30)

		self.assertTrue(payload["allowed"])
		self.assertEqual(len(payload["items"]), MAX_HOME_BOX_ITEMS)
		self.assertEqual(
			payload["items"][0],
			{"name": "Fan Box", "item_group": "Fan Box", "actual_qty": 50.0, "stock_uom": "PC"},
		)
		self.assertEqual(
			payload["items"][1],
			{"name": "Ventoguard", "item_group": "Ventoguard", "actual_qty": 15.0, "stock_uom": "PC"},
		)
		self.assertEqual(get_list.call_args.kwargs["limit_page_length"], 0)
		self.assertEqual(
			get_list.call_args.kwargs["filters"],
			{
				"creation": [">=", "2026-12-04 00:00:00"],
				"actual_qty": [">", 0],
				"is_cancelled": 0,
			},
		)

	def test_dispatch_notes_filters_today_and_counts_items(self):
		mock_notes = [
			{
				"name": f"DN-26-000{i}",
				"customer": f"CUST-{i}",
				"customer_name": "" if i == 1 else f"Dealer {i}",
				"posting_date": "2026-12-04",
				"creation": "2026-12-04 09:00:00",
			}
			for i in range(1, 11)
		]
		mock_counts = [{"parent": f"DN-26-000{i}", "item_count": i + 1} for i in range(1, 10)]

		with (
			patch("srv_erp.home_dashboard.frappe.has_permission", return_value=True),
			patch("srv_erp.home_dashboard.nowdate", return_value="2026-12-04"),
			patch("srv_erp.home_dashboard.frappe.get_list", return_value=mock_notes) as get_list,
			patch("srv_erp.home_dashboard.frappe.db.sql", return_value=mock_counts) as db_sql,
		):
			payload = get_dispatch_notes(limit=20)

		self.assertTrue(payload["allowed"])
		self.assertEqual(len(payload["items"]), MAX_HOME_BOX_ITEMS)
		self.assertEqual(payload["items"][0]["customer_name"], "CUST-1")
		self.assertEqual(payload["items"][0]["item_count"], 2)
		self.assertEqual(payload["items"][1]["customer_name"], "Dealer 2")
		self.assertEqual(payload["items"][9]["item_count"], 0)
		self.assertEqual(get_list.call_args.kwargs["limit_page_length"], MAX_HOME_BOX_ITEMS)
		self.assertEqual(
			get_list.call_args.kwargs["filters"],
			{
				"creation": [">=", "2026-12-04 00:00:00"],
				"docstatus": 1,
				"is_return": 0,
			},
		)
		db_sql.assert_called_once()

	def test_pending_sales_orders_live_query_returns_valid_shape(self):
		result = get_home_dashboard_data()
		pending = result["pending_sales_orders"]
		low_balance = result["low_balance_items"]
		incoming = result["incoming_stock"]
		dispatch = result["dispatch"]
		self.assertTrue(pending["allowed"])
		self.assertTrue(low_balance["allowed"])
		self.assertTrue(incoming["allowed"])
		self.assertTrue(dispatch["allowed"])
		self.assertLessEqual(len(pending["items"]), MAX_HOME_BOX_ITEMS)
		self.assertLessEqual(len(low_balance["items"]), MAX_HOME_BOX_ITEMS)
		self.assertLessEqual(len(incoming["items"]), MAX_HOME_BOX_ITEMS)
		self.assertLessEqual(len(dispatch["items"]), MAX_HOME_BOX_ITEMS)
		for row in pending["items"]:
			self.assertTrue(row["name"])
			self.assertIn("customer_name", row)
			self.assertIsInstance(row["item_count"], int)
			self.assertGreaterEqual(row["item_count"], 0)
		for row in low_balance["items"]:
			self.assertTrue(row["name"])
			self.assertIn("item_name", row)
			self.assertIsInstance(row["current_stock"], float)
		for row in incoming["items"]:
			self.assertTrue(row["name"])
			self.assertIn("item_group", row)
			self.assertGreater(row["actual_qty"], 0)
		for row in dispatch["items"]:
			self.assertTrue(row["name"])
			self.assertIn("customer_name", row)
			self.assertIsInstance(row["item_count"], int)
			self.assertGreaterEqual(row["item_count"], 0)
