import json
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe
from erpnext.selling.doctype.sales_order.test_sales_order import make_sales_order
from erpnext.stock.doctype.item.test_item import make_item
from frappe.tests.utils import FrappeTestCase

from srv_erp.selling import sales_items_api
from srv_erp.workspace import (
	MASTER_SECTION_ID,
	MASTER_SPACER_ID,
	ensure_home_workspace_shortcuts,
)


class TestSalesItemsApiUnit(TestCase):
	def test_rejects_user_without_sales_order_read_permission(self):
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=False),
			patch.object(sales_items_api.frappe, "throw", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				sales_items_api.get_sales_order_items()

	def test_returns_empty_data_and_pagination_when_total_count_is_zero(self):
		db = Mock()
		db.sql.return_value = [(0,)]
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				return_value="select `name` from `tabSales Order`",
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_sales_order_items(page=2, page_size=20)

		self.assertEqual(result["data"], [])
		self.assertEqual(
			result["pagination"],
			{
				"page": 2,
				"page_size": 20,
				"total_count": 0,
				"total_pages": 0,
				"has_next": False,
				"has_prev": True,
			},
		)
		db.sql.assert_called_once()

	def test_serializes_uom_conversion_dates_and_bin_quantities(self):
		db = Mock()
		db.sql.side_effect = [
			[(25,)],
			[
				frappe._dict(
					sales_order="SO-0001",
					sales_order_item="row-1",
					transaction_date=date(2026, 12, 1),
					delivery_date=date(2026, 12, 5),
					status="To Deliver and Bill",
					company="SRV Electricals",
					customer="CUST-1",
					customer_name="Customer One",
					item_code="ITEM-1",
					item_name="Item One",
					uom="Box",
					stock_uom="PC",
					conversion_factor=12.0,
					warehouse="Stores - SE",
					so_requested_qty=5.0,
					so_delivered_qty=2.0,
				)
			],
			[
				frappe._dict(
					item_code="ITEM-1",
					company="SRV Electricals",
					actual_qty=100.0,
					projected_qty=80.0,
				)
			],
		]

		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				return_value="select `name` from `tabSales Order`",
			) as get_list,
			patch.object(
				sales_items_api,
				"getdate",
				side_effect=lambda *a: date(2026, 12, 2) if not a else frappe.utils.getdate(*a),
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_sales_order_items(
				page="1",
				page_size="10",
				company="SRV Electricals",
				pending_only="1",
				search="50%_off\\test",
			)

		get_list.assert_called_once_with(
			"Sales Order",
			fields=["name"],
			filters={
				"docstatus": 1,
				"status": ["!=", "Closed"],
				"company": "SRV Electricals",
			},
			order_by=None,
			limit_page_length=0,
			distinct=True,
			run=False,
		)

		count_sql, count_params = db.sql.call_args_list[0].args
		self.assertIn("COALESCE(soi.qty, 0) > COALESCE(soi.delivered_qty, 0)", count_sql)
		self.assertEqual(count_params["search"], "%50\\%\\_off\\\\test%")

		rows_sql, rows_params = db.sql.call_args_list[1].args
		self.assertIn("COALESCE(soi.delivery_date, so.delivery_date) ASC", rows_sql)
		self.assertIn("so.creation ASC", rows_sql)
		self.assertNotIn("priority_cutoff_date", rows_params)

		self.assertEqual(
			result["pagination"],
			{
				"page": 1,
				"page_size": 10,
				"total_count": 25,
				"total_pages": 3,
				"has_next": True,
				"has_prev": False,
			},
		)
		self.assertEqual(
			result["data"],
			[
				{
					"sales_order": "SO-0001",
					"sales_order_item": "row-1",
					"transaction_date": "2026-12-01",
					"delivery_date": "2026-12-05",
					"status": "To Deliver and Bill",
					"company": "SRV Electricals",
					"customer": "CUST-1",
					"customer_name": "Customer One",
					"item_code": "ITEM-1",
					"item_name": "Item One",
					"uom": "Box",
					"stock_uom": "PC",
					"conversion_factor": 12.0,
					"warehouse": "Stores - SE",
					"requested_qty": 60.0,
					"delivered_qty": 24.0,
					"pending_qty": 36.0,
					"available_qty": 100.0,
					"projected_qty": 80.0,
					"so_requested_qty": 5.0,
					"so_delivered_qty": 2.0,
					"so_pending_qty": 3.0,
				}
			],
		)

	def test_clamps_invalid_page_and_page_size(self):
		db = Mock()
		db.sql.return_value = [(0,)]
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				return_value="select `name` from `tabSales Order`",
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_sales_order_items(page=-5, page_size=9999)

		self.assertEqual(result["pagination"]["page"], 1)
		self.assertEqual(result["pagination"]["page_size"], sales_items_api.MAX_PAGE_SIZE)

	def test_grouped_serializes_single_and_mixed_uom_rows(self):
		db = Mock()
		db.sql.side_effect = [
			[(2,)],
			[
				frappe._dict(
					item_code="ITEM-1",
					item_name="Item One",
					company="SRV Electricals",
					stock_uom="PC",
					order_count=3,
					transaction_date=date(2026, 11, 1),
					delivery_date=date(2026, 11, 10),
					uom="Box",
					conversion_factor=10.0,
					so_requested_qty=5.0,
					so_delivered_qty=1.0,
					so_pending_qty=4.0,
					requested_qty=50.0,
					delivered_qty=10.0,
					pending_qty=40.0,
				),
				frappe._dict(
					item_code="ITEM-2",
					item_name="Item Two",
					company="SRV Electricals",
					stock_uom="PC",
					order_count=2,
					transaction_date=date(2026, 11, 5),
					delivery_date=date(2026, 12, 10),
					uom=None,
					conversion_factor=None,
					so_requested_qty=None,
					so_delivered_qty=None,
					so_pending_qty=None,
					requested_qty=35.0,
					delivered_qty=5.0,
					pending_qty=30.0,
				),
			],
			[
				frappe._dict(
					item_code="ITEM-1",
					company="SRV Electricals",
					actual_qty=100.0,
					projected_qty=60.0,
				),
			],
		]

		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				return_value="select `name` from `tabSales Order`",
			),
			patch.object(
				sales_items_api,
				"getdate",
				side_effect=lambda *a: date(2026, 12, 2) if not a else frappe.utils.getdate(*a),
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_grouped_sales_order_items(
				company="SRV Electricals", pending_only=1
			)

		self.assertEqual(result["pagination"]["total_count"], 2)
		self.assertEqual(result["data"][0]["uom"], "Box")
		self.assertEqual(result["data"][0]["so_pending_qty"], 4.0)
		self.assertEqual(result["data"][0]["pending_qty"], 40.0)
		self.assertEqual(result["data"][0]["available_qty"], 100.0)
		self.assertIsNone(result["data"][1]["uom"])
		self.assertIsNone(result["data"][1]["so_pending_qty"])
		self.assertEqual(result["data"][1]["pending_qty"], 30.0)
		self.assertEqual(result["data"][1]["available_qty"], 0.0)

	def test_by_item_group_requires_item_group_permission(self):
		with (
			patch.object(
				sales_items_api.frappe,
				"has_permission",
				side_effect=lambda doctype, ptype: doctype != "Item Group",
			),
			patch.object(sales_items_api.frappe, "throw", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				sales_items_api.get_sales_order_items_by_item_group(item_group="Ventoguard")

	def test_by_item_group_returns_empty_for_unknown_item_group(self):
		db = Mock()
		db.get_value.return_value = None
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_sales_order_items_by_item_group(
				item_group="Does Not Exist", page=1, page_size=15
			)

		self.assertEqual(result["data"], [])
		self.assertEqual(
			result["pagination"],
			{
				"page": 1,
				"page_size": 15,
				"total_count": 0,
				"total_pages": 0,
				"has_next": False,
				"has_prev": False,
			},
		)
		db.sql.assert_not_called()

	def test_by_item_group_accepts_item_group_id_and_returns_same_format(self):
		db = Mock()
		db.get_value.return_value = frappe._dict(lft=10, rgt=25)
		db.sql.side_effect = [
			[(1,)],
			[
				frappe._dict(
					sales_order="SO-0010",
					sales_order_item="row-10",
					transaction_date=date(2026, 12, 1),
					delivery_date=date(2026, 12, 3),
					status="To Deliver and Bill",
					company="SRV Electricals",
					customer="CUST-1",
					customer_name="Customer One",
					item_code="ITEM-1",
					item_name="Item One",
					uom="PC",
					stock_uom="PC",
					conversion_factor=1.0,
					warehouse="Stores - SE",
					so_requested_qty=5.0,
					so_delivered_qty=1.0,
				)
			],
			[
				frappe._dict(
					item_code="ITEM-1",
					company="SRV Electricals",
					actual_qty=20.0,
					projected_qty=16.0,
				)
			],
		]

		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				side_effect=[
					"select distinct `name` from `tabItem Group`",
					"select `name` from `tabSales Order`",
				],
			) as get_list,
			patch.object(
				sales_items_api,
				"getdate",
				side_effect=lambda *a: date(2026, 12, 2) if not a else frappe.utils.getdate(*a),
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_sales_order_items_by_item_group(
				item_group_id="Parent Group",
				company="SRV Electricals",
				pending_only=1,
			)

		self.assertEqual(get_list.call_args_list[0].args[0], "Item Group")
		self.assertEqual(
			get_list.call_args_list[0].kwargs["filters"],
			{"lft": [">=", 10], "rgt": ["<=", 25]},
		)
		count_sql = db.sql.call_args_list[0].args[0]
		self.assertIn("INNER JOIN (select distinct `name` from `tabItem Group`) permitted_ig", count_sql)
		self.assertEqual(result["pagination"]["total_count"], 1)
		self.assertEqual(result["data"][0]["sales_order"], "SO-0010")
		self.assertEqual(result["data"][0]["pending_qty"], 4.0)
		self.assertEqual(result["data"][0]["available_qty"], 20.0)

	def test_get_items_requires_item_read_permission(self):
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=False),
			patch.object(sales_items_api.frappe, "throw", side_effect=frappe.PermissionError),
		):
			with self.assertRaises(frappe.PermissionError):
				sales_items_api.get_items()

	def test_get_items_returns_unpaginated_or_paginated_payload(self):
		db = Mock()
		db.sql.side_effect = [
			[(2,)],
			[
				frappe._dict(
					item_code="ITEM-1",
					item_name="Alpha Item",
					item_group="Ventoguard",
					stock_uom="PC",
				),
				frappe._dict(
					item_code="ITEM-2",
					item_name="Beta Item",
					item_group="Ventoguard",
					stock_uom="PC",
				),
			],
		]

		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(
				sales_items_api.frappe,
				"get_list",
				return_value="select distinct `name` from `tabItem`",
			),
			patch.object(sales_items_api.frappe, "db", db),
		):
			result = sales_items_api.get_items(search="Item")

		self.assertEqual(len(result["data"]), 2)
		self.assertEqual(
			result["pagination"],
			{
				"page": 1,
				"page_size": 2,
				"total_count": 2,
				"total_pages": 1,
				"has_next": False,
				"has_prev": False,
			},
		)
		self.assertEqual(db.sql.call_args_list[0].args[1]["search"], "%Item%")

	def test_v2_rejects_invalid_stock_status(self):
		with (
			patch.object(sales_items_api.frappe, "has_permission", return_value=True),
			patch.object(sales_items_api.frappe, "throw", side_effect=frappe.ValidationError),
		):
			with self.assertRaises(frappe.ValidationError):
				sales_items_api.get_sales_order_items_v2(stock_status="invalid")

	def test_v2_serializes_fifo_allocation_fields(self):
		row = frappe._dict(
			sales_order="SO-0002",
			sales_order_item="row-2",
			transaction_date=date(2026, 12, 10),
			delivery_date=date(2026, 12, 11),
			status="To Deliver and Bill",
			company="SRV Electricals",
			customer="CUST-2",
			customer_name="Customer Two",
			item_code="ITEM-1",
			item_name="Item One",
			uom="Box",
			stock_uom="PC",
			conversion_factor=10.0,
			warehouse="Stores - SE",
			so_requested_qty=10.0,
			so_delivered_qty=0.0,
			pending_qty=100.0,
			available_qty=100.0,
			projected_qty=-100.0,
			cum_pending_qty=200.0,
			total_item_pending_qty=200.0,
		)
		serialized = sales_items_api._serialize_v2_row(row)
		self.assertEqual(serialized["allocated_qty"], 0.0)
		self.assertEqual(serialized["remaining_stock_qty"], 0.0)
		self.assertEqual(serialized["shortfall_qty"], 100.0)
		self.assertEqual(serialized["total_item_pending_qty"], 200.0)
		self.assertEqual(serialized["stock_status"], "pending")

		covered = sales_items_api._serialize_v2_row(frappe._dict({**row, "cum_pending_qty": 100.0}))
		self.assertEqual(covered["allocated_qty"], 100.0)
		self.assertEqual(covered["remaining_stock_qty"], 100.0)
		self.assertEqual(covered["shortfall_qty"], 0.0)
		self.assertEqual(covered["stock_status"], "completed")


class TestSalesItemsApiIntegration(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = "_Test Sales Items Company"
		cls.abbr = "SIA"
		cls.customer_1 = "_Test SIA Customer 1"
		cls.customer_2 = "_Test SIA Customer 2"
		cls.warehouse_1 = f"Stores - {cls.abbr}"
		cls.warehouse_2 = f"Finished Goods - {cls.abbr}"

		if not frappe.db.exists("Company", cls.company):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": cls.company,
					"abbr": cls.abbr,
					"country": "India",
					"default_currency": "INR",
					"chart_of_accounts": "Standard",
					"enable_perpetual_inventory": 0,
				}
			).insert()

		if not frappe.db.exists("Customer Group", "_Test SIA Group"):
			frappe.get_doc(
				{
					"doctype": "Customer Group",
					"customer_group_name": "_Test SIA Group",
					"parent_customer_group": "All Customer Groups",
					"is_group": 0,
				}
			).insert()

		if not frappe.db.exists("Territory", "_Test SIA Territory"):
			frappe.get_doc(
				{
					"doctype": "Territory",
					"territory_name": "_Test SIA Territory",
					"parent_territory": "All Territories",
					"is_group": 0,
				}
			).insert()

		for customer_name in (cls.customer_1, cls.customer_2):
			if not frappe.db.exists("Customer", customer_name):
				frappe.get_doc(
					{
						"doctype": "Customer",
						"customer_name": customer_name,
						"customer_type": "Company",
						"customer_group": "_Test SIA Group",
						"territory": "_Test SIA Territory",
					}
				).insert()

		if not frappe.db.exists("UOM", "Box"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Box"}).insert()
		if not frappe.db.exists("UOM", "Nos"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Nos"}).insert()

		cls.item_1 = make_item(
			"_Test SIA Item 1",
			{
				"is_stock_item": 1,
				"stock_uom": "Nos",
				"uoms": [{"uom": "Box", "conversion_factor": 10}],
			},
		).name
		cls.item_2 = make_item(
			"_Test SIA Item 2",
			{
				"is_stock_item": 1,
				"stock_uom": "Nos",
			},
		).name

		cls._upsert_bin(cls.item_1, cls.warehouse_1, actual_qty=25, projected_qty=20)
		cls._upsert_bin(cls.item_1, cls.warehouse_2, actual_qty=15, projected_qty=15)
		cls._upsert_bin(cls.item_2, cls.warehouse_1, actual_qty=50, projected_qty=45)
		frappe.db.commit()

	@classmethod
	def _upsert_bin(cls, item_code, warehouse, actual_qty, projected_qty):
		bin_name = frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": warehouse}, "name"
		)
		if not bin_name:
			doc = frappe.get_doc(
				{
					"doctype": "Bin",
					"item_code": item_code,
					"warehouse": warehouse,
					"stock_uom": "Nos",
					"actual_qty": actual_qty,
					"projected_qty": projected_qty,
				}
			)
			doc.insert(ignore_permissions=True)
			bin_name = doc.name
		frappe.db.set_value(
			"Bin",
			bin_name,
			{"actual_qty": actual_qty, "projected_qty": projected_qty},
			update_modified=False,
		)

	def setUp(self):
		frappe.set_user("Administrator")
		if frappe.get_meta("SRV Settings").has_field("enable_sales_order_item_approval"):
			frappe.db.set_single_value("SRV Settings", "enable_sales_order_item_approval", 0)
		for workflow in frappe.get_all(
			"Workflow", filters={"document_type": "Sales Order", "is_active": 1}, pluck="name"
		):
			frappe.db.set_value("Workflow", workflow, "is_active", 0)
		frappe.clear_cache(doctype="Workflow")

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_cache()
		frappe.set_user("Administrator")

	def _create_sales_order(
		self,
		customer,
		item_code,
		qty,
		uom="Nos",
		conversion_factor=1,
		warehouse=None,
		transaction_date="2026-12-01",
		delivery_date="2026-12-05",
		submit=True,
	):
		so = make_sales_order(
			company=self.company,
			customer=customer,
			item_code=item_code,
			qty=qty,
			uom=uom,
			conversion_factor=conversion_factor,
			warehouse=warehouse or self.warehouse_1,
			transaction_date=transaction_date,
			delivery_date=delivery_date,
			do_not_save=True,
		)
		if so.meta.has_field("brand_filter") and not so.brand_filter:
			so.brand_filter = frappe.db.get_value("Brand", {}, "name") or "SRV"
		so.delivery_date = delivery_date
		for item in so.items:
			item.delivery_date = delivery_date
		so.insert()
		if submit:
			so.submit()
		return so

	def test_fetches_pending_items_with_stock_and_filters(self):
		# pending_qty = (6 - 1) * 10 = 50 Nos > available_qty (40 Nos) -> shown
		so_pending = self._create_sales_order(
			customer=self.customer_1,
			item_code=self.item_1,
			qty=6,
			uom="Box",
			conversion_factor=10,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-06",
		)
		frappe.db.set_value(
			"Sales Order Item",
			so_pending.items[0].name,
			"delivered_qty",
			1,
			update_modified=False,
		)

		# pending_qty = 10 Nos <= available_qty (50 Nos) -> hidden (enough stock)
		so_enough_stock = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_2,
			qty=10,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
			delivery_date="2026-12-03",
		)

		# pending_qty = 0 Nos -> hidden even when pending_only=0
		so_delivered = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_2,
			qty=4,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
			delivery_date="2026-12-04",
		)
		frappe.db.set_value(
			"Sales Order Item",
			so_delivered.items[0].name,
			"delivered_qty",
			4,
			update_modified=False,
		)

		so_closed = self._create_sales_order(
			customer=self.customer_1,
			item_code=self.item_2,
			qty=2,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
		)
		so_closed.update_status("Closed")

		self._create_sales_order(
			customer=self.customer_1,
			item_code=self.item_1,
			qty=9,
			warehouse=self.warehouse_1,
			submit=False,
		)

		self._upsert_bin(self.item_1, self.warehouse_1, actual_qty=25, projected_qty=20)
		self._upsert_bin(self.item_1, self.warehouse_2, actual_qty=15, projected_qty=15)
		self._upsert_bin(self.item_2, self.warehouse_1, actual_qty=50, projected_qty=45)

		pending_res = sales_items_api.get_sales_order_items(
			page=1,
			page_size=20,
			company=self.company,
			pending_only=1,
		)
		self.assertEqual(pending_res["pagination"]["total_count"], 1)
		self.assertEqual(len(pending_res["data"]), 1)

		row = pending_res["data"][0]
		self.assertEqual(row["sales_order"], so_pending.name)
		self.assertEqual(row["sales_order_item"], so_pending.items[0].name)
		self.assertEqual(row["transaction_date"], "2026-12-02")
		self.assertEqual(row["delivery_date"], "2026-12-06")
		self.assertEqual(row["company"], self.company)
		self.assertEqual(row["customer"], self.customer_1)
		self.assertEqual(row["uom"], "Box")
		self.assertEqual(row["stock_uom"], "Nos")
		self.assertEqual(row["conversion_factor"], 10.0)
		self.assertEqual(row["warehouse"], self.warehouse_1)
		self.assertEqual(row["so_requested_qty"], 6.0)
		self.assertEqual(row["so_delivered_qty"], 1.0)
		self.assertEqual(row["so_pending_qty"], 5.0)
		self.assertEqual(row["requested_qty"], 60.0)
		self.assertEqual(row["delivered_qty"], 10.0)
		self.assertEqual(row["pending_qty"], 50.0)
		# Stock across warehouse_1 (25) + warehouse_2 (15) = 40
		self.assertEqual(row["available_qty"], 40.0)
		self.assertEqual(row["projected_qty"], 35.0)

		# Specific warehouse selects only that Bin's stock (2026-12-03 item_2 first, then 2026-12-06 item_1)
		wh_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=1,
			warehouse=self.warehouse_2,
		)
		self.assertEqual([r["sales_order"] for r in wh_res["data"]], [so_enough_stock.name, so_pending.name])
		self.assertEqual(wh_res["data"][0]["available_qty"], 0.0)
		self.assertEqual(wh_res["data"][1]["available_qty"], 15.0)
		self.assertEqual(wh_res["data"][1]["projected_qty"], 15.0)

		# Even with pending_only=0, items with enough stock (so_enough_stock, so_delivered) stay hidden
		all_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=0,
			page_size=20,
			page=1,
		)
		self.assertEqual([r["sales_order"] for r in all_res["data"]], [so_pending.name])
		self.assertEqual(all_res["pagination"]["total_count"], 1)

		# Warehouse where item_2 has 0 stock reveals so_enough_stock (0 < 10)
		wh2_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=0,
			warehouse=self.warehouse_2,
		)
		self.assertEqual(
			{r["sales_order"] for r in wh2_res["data"]},
			{so_pending.name, so_enough_stock.name},
		)

		# Desk popup helper still returns all matching rows regardless of stock sufficiency
		popup_res = sales_items_api.get_grouped_item_sales_orders(
			company=self.company,
			pending_only=0,
			page_size=20,
		)
		self.assertEqual(
			{r["sales_order"] for r in popup_res["data"]},
			{so_pending.name, so_enough_stock.name, so_delivered.name},
		)

		# shortage_only=0 / "false" includes items with enough stock
		with_enough_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=1,
			shortage_only="false",
			page_size=20,
		)
		self.assertEqual(
			{r["sales_order"] for r in with_enough_res["data"]},
			{so_pending.name, so_enough_stock.name},
		)

		# Search, customer, and item_code filters
		search_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=0,
			search=so_pending.name,
		)
		self.assertEqual([r["sales_order"] for r in search_res["data"]], [so_pending.name])

		cust_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=0,
			customer=self.customer_1,
		)
		self.assertEqual([r["sales_order"] for r in cust_res["data"]], [so_pending.name])

		item_res = sales_items_api.get_sales_order_items(
			company=self.company,
			pending_only=0,
			item_code=self.item_1,
		)
		self.assertEqual([r["sales_order"] for r in item_res["data"]], [so_pending.name])

	def test_orders_by_delivery_date_with_date_window_and_item_name_filters(self):
		self._upsert_bin(self.item_1, self.warehouse_1, actual_qty=0, projected_qty=0)
		self._upsert_bin(self.item_1, self.warehouse_2, actual_qty=0, projected_qty=0)
		orders = [
			("due_in_2_newer", "2026-12-04", "2026-12-01 12:00:00"),
			("overdue_older", "2026-12-01", "2026-12-01 09:00:00"),
			("due_today_newest", "2026-12-02", "2026-12-01 15:00:00"),
			("later_oldest_created", "2026-12-10", "2026-11-15 08:00:00"),
			("later_newer_created", "2026-12-07", "2026-11-20 08:00:00"),
		]
		created_names = {}
		for key, delivery_date, creation_ts in orders:
			so = self._create_sales_order(
				customer=self.customer_2,
				item_code=self.item_1,
				qty=1,
				warehouse=self.warehouse_1,
				transaction_date="2026-12-01",
				delivery_date=delivery_date,
			)
			frappe.db.set_value(
				"Sales Order",
				so.name,
				"creation",
				creation_ts,
				update_modified=False,
			)
			created_names[key] = so.name

		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 4) if not a else frappe.utils.getdate(*a),
		):
			all_res = sales_items_api.get_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				page_size=20,
			)
			from_today_res = sales_items_api.get_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				from_today=1,
				page_size=20,
			)
			older_res = sales_items_api.get_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				older_orders=1,
				page_size=20,
			)
			name_res = sales_items_api.get_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				item_name="_Test SIA Item 1",
				pending_only=1,
				page_size=20,
			)

		self.assertEqual(
			[r["sales_order"] for r in all_res["data"]],
			[
				created_names["overdue_older"],
				created_names["due_today_newest"],
				created_names["due_in_2_newer"],
				created_names["later_newer_created"],
				created_names["later_oldest_created"],
			],
		)
		self.assertEqual(
			[r["sales_order"] for r in from_today_res["data"]],
			[
				created_names["due_in_2_newer"],
				created_names["later_newer_created"],
				created_names["later_oldest_created"],
			],
		)
		self.assertEqual(
			[r["sales_order"] for r in older_res["data"]],
			[
				created_names["overdue_older"],
				created_names["due_today_newest"],
			],
		)
		self.assertEqual(len(name_res["data"]), 5)

	def test_home_workspace_master_section_has_sales_order_items_page_shortcut(self):
		ensure_home_workspace_shortcuts()
		ensure_home_workspace_shortcuts()

		workspace = frappe.get_doc("Workspace", "Home")
		shortcut = next(
			(row for row in workspace.shortcuts if row.label == "Sales Order Items"),
			None,
		)
		self.assertIsNotNone(shortcut)
		self.assertEqual(shortcut.type, "Page")
		self.assertEqual(shortcut.link_to, "sales-order-items")

		content = json.loads(workspace.content)
		master_header_idx = next(
			i for i, b in enumerate(content) if b.get("id") == MASTER_SECTION_ID
		)
		master_spacer_idx = next(
			i for i, b in enumerate(content) if b.get("id") == MASTER_SPACER_ID
		)
		shortcut_indices = [
			i
			for i, b in enumerate(content)
			if b.get("type") == "shortcut"
			and b.get("data", {}).get("shortcut_name") == "Sales Order Items"
		]
		self.assertEqual(len(shortcut_indices), 1)
		self.assertGreater(shortcut_indices[0], master_header_idx)
		self.assertLess(shortcut_indices[0], master_spacer_idx)

		page_doc = frappe.get_doc("Page", "sales-order-items")
		page_doc.load_assets()
		self.assertIn("srv_erp.selling.sales_items_api.get_grouped_sales_order_items", page_doc.script)
		self.assertIn("srv_erp.selling.sales_items_api.get_grouped_item_sales_orders", page_doc.script)
		self.assertIn("View Sale Orders", page_doc.script)
		self.assertIn(".sales-order-items-page", page_doc.style)

	def test_grouped_sales_order_items_sums_quantities_and_orders_by_priority(self):
		so_1 = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_1,
			qty=3,
			uom="Box",
			conversion_factor=10,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
			delivery_date="2026-12-03",
		)
		frappe.db.set_value(
			"Sales Order Item", so_1.items[0].name, "delivered_qty", 1, update_modified=False
		)
		frappe.db.set_value(
			"Sales Order", so_1.name, "creation", "2026-12-01 09:00:00", update_modified=False
		)

		so_2 = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_1,
			qty=5,
			uom="Box",
			conversion_factor=10,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-08",
		)
		frappe.db.set_value(
			"Sales Order Item", so_2.items[0].name, "delivered_qty", 2, update_modified=False
		)
		frappe.db.set_value(
			"Sales Order", so_2.name, "creation", "2026-12-02 09:00:00", update_modified=False
		)

		so_3 = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_2,
			qty=10,
			uom="Nos",
			conversion_factor=1,
			warehouse=self.warehouse_1,
			transaction_date="2026-11-25",
			delivery_date="2026-12-10",
		)
		frappe.db.set_value(
			"Sales Order", so_3.name, "creation", "2026-11-25 08:00:00", update_modified=False
		)

		self._upsert_bin(self.item_1, self.warehouse_1, actual_qty=25, projected_qty=20)
		self._upsert_bin(self.item_1, self.warehouse_2, actual_qty=15, projected_qty=15)
		self._upsert_bin(self.item_2, self.warehouse_1, actual_qty=50, projected_qty=45)

		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 2) if not a else frappe.utils.getdate(*a),
		):
			res = sales_items_api.get_grouped_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				page_size=20,
			)

		self.assertEqual(res["pagination"]["total_count"], 2)
		self.assertEqual([r["item_code"] for r in res["data"]], [self.item_1, self.item_2])

		row1 = res["data"][0]
		self.assertEqual(row1["order_count"], 2)
		self.assertEqual(row1["delivery_date"], "2026-12-03")
		self.assertEqual(row1["transaction_date"], "2026-12-01")
		self.assertEqual(row1["uom"], "Box")
		self.assertEqual(row1["stock_uom"], "Nos")
		self.assertEqual(row1["so_requested_qty"], 8.0)
		self.assertEqual(row1["so_delivered_qty"], 3.0)
		self.assertEqual(row1["so_pending_qty"], 5.0)
		self.assertEqual(row1["requested_qty"], 80.0)
		self.assertEqual(row1["delivered_qty"], 30.0)
		self.assertEqual(row1["pending_qty"], 50.0)
		self.assertEqual(row1["available_qty"], 40.0)

		# Mixed UOMs on the same item fall back to stock_uom totals cleanly
		so_4 = self._create_sales_order(
			customer=self.customer_2,
			item_code=self.item_1,
			qty=4,
			uom="Nos",
			conversion_factor=1,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-09",
		)
		self.assertTrue(so_4.name)
		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 2) if not a else frappe.utils.getdate(*a),
		):
			mixed_res = sales_items_api.get_grouped_sales_order_items(
				company=self.company,
				customer=self.customer_2,
				item_code=self.item_1,
				pending_only=1,
			)

		mixed_row = mixed_res["data"][0]
		self.assertEqual(mixed_row["order_count"], 3)
		self.assertIsNone(mixed_row["uom"])
		self.assertIsNone(mixed_row["so_pending_qty"])
		self.assertEqual(mixed_row["requested_qty"], 84.0)
		self.assertEqual(mixed_row["delivered_qty"], 30.0)
		self.assertEqual(mixed_row["pending_qty"], 54.0)

	def test_by_item_group_filters_descendants_and_respects_user_permissions(self):
		parent_group = "_Test SIA Group Parent"
		child_a = "_Test SIA Group Child A"
		child_b = "_Test SIA Group Child B"

		for group_name, parent_name, is_group in (
			(parent_group, "All Item Groups", 1),
			(child_a, parent_group, 0),
			(child_b, parent_group, 0),
		):
			if not frappe.db.exists("Item Group", group_name):
				frappe.get_doc(
					{
						"doctype": "Item Group",
						"item_group_name": group_name,
						"parent_item_group": parent_name,
						"is_group": is_group,
					}
				).insert()

		item_a = make_item(
			"_Test SIA Group Item A",
			{"is_stock_item": 1, "stock_uom": "Nos", "item_group": child_a},
		).name
		item_b = make_item(
			"_Test SIA Group Item B",
			{"is_stock_item": 1, "stock_uom": "Nos", "item_group": child_b},
		).name
		item_c = make_item(
			"_Test SIA Group Item C",
			{"is_stock_item": 1, "stock_uom": "Nos", "item_group": child_a},
		).name

		so_a = self._create_sales_order(
			customer=self.customer_2,
			item_code=item_a,
			qty=3,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
			delivery_date="2026-12-03",
		)
		so_b = self._create_sales_order(
			customer=self.customer_2,
			item_code=item_b,
			qty=7,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-04",
		)
		# Enough stock for item_c (10 >= 5) -> excluded when shortage_only=1 (default), included when shortage_only=false
		so_c = self._create_sales_order(
			customer=self.customer_2,
			item_code=item_c,
			qty=5,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-04",
		)
		self._upsert_bin(item_c, self.warehouse_1, actual_qty=10, projected_qty=5)

		leaf_res = sales_items_api.get_sales_order_items_by_item_group(
			item_group=child_a,
			company=self.company,
			customer=self.customer_2,
			pending_only=0,
		)
		self.assertEqual([r["sales_order"] for r in leaf_res["data"]], [so_a.name])

		leaf_with_stock_res = sales_items_api.get_sales_order_items_by_item_group(
			item_group=child_a,
			company=self.company,
			customer=self.customer_2,
			pending_only=1,
			shortage_only="false",
		)
		self.assertEqual(
			{r["sales_order"] for r in leaf_with_stock_res["data"]},
			{so_a.name, so_c.name},
		)
		self.assertEqual(
			set(leaf_res["data"][0].keys()),
			{
				"sales_order",
				"sales_order_item",
				"transaction_date",
				"delivery_date",
				"status",
				"company",
				"customer",
				"customer_name",
				"item_code",
				"item_name",
				"uom",
				"stock_uom",
				"conversion_factor",
				"warehouse",
				"requested_qty",
				"delivered_qty",
				"pending_qty",
				"available_qty",
				"projected_qty",
				"so_requested_qty",
				"so_delivered_qty",
				"so_pending_qty",
			},
		)

		parent_res = sales_items_api.get_sales_order_items_by_item_group(
			item_group_id=parent_group,
			company=self.company,
			customer=self.customer_2,
			pending_only=1,
		)
		self.assertEqual([r["sales_order"] for r in parent_res["data"]], [so_a.name, so_b.name])

		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 4) if not a else frappe.utils.getdate(*a),
		):
			group_from_today = sales_items_api.get_sales_order_items_by_item_group(
				item_group=parent_group,
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				from_today=1,
			)
			group_older = sales_items_api.get_sales_order_items_by_item_group(
				item_group=parent_group,
				company=self.company,
				customer=self.customer_2,
				pending_only=1,
				older_orders=1,
			)
		self.assertEqual([r["sales_order"] for r in group_from_today["data"]], [so_b.name])
		self.assertEqual([r["sales_order"] for r in group_older["data"]], [so_a.name])

		group_by_name = sales_items_api.get_sales_order_items_by_item_group(
			item_group=parent_group,
			company=self.company,
			customer=self.customer_2,
			item_name="Group Item B",
			pending_only=1,
		)
		self.assertEqual([r["sales_order"] for r in group_by_name["data"]], [so_b.name])

		test_user = "sia-group-supervisor@example.com"
		if not frappe.db.exists("User", test_user):
			with patch("srv_erp.user_email_verification._check_otp"):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": test_user,
						"first_name": "SIA Supervisor",
						"send_welcome_email": 0,
						"roles": [
							{"role": "Stock User"},
							{"role": "SRV Production Supervisor"},
						],
					}
				).insert()

		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": test_user,
				"allow": "Item Group",
				"for_value": child_a,
				"apply_to_all_doctypes": 1,
			}
		).insert()

		frappe.set_user(test_user)
		# Even when requesting the parent group or no group, only Child A is returned
		scoped_parent_res = sales_items_api.get_sales_order_items_by_item_group(
			item_group=parent_group,
			company=self.company,
			customer=self.customer_2,
			pending_only=1,
		)
		self.assertEqual([r["sales_order"] for r in scoped_parent_res["data"]], [so_a.name])

		scoped_all_res = sales_items_api.get_sales_order_items_by_item_group(
			company=self.company,
			customer=self.customer_2,
			pending_only=1,
		)
		self.assertEqual([r["sales_order"] for r in scoped_all_res["data"]], [so_a.name])

		denied_group_res = sales_items_api.get_sales_order_items_by_item_group(
			item_group=child_b,
			company=self.company,
			customer=self.customer_2,
			pending_only=1,
		)
		self.assertEqual(denied_group_res["data"], [])
		self.assertEqual(denied_group_res["pagination"]["total_count"], 0)

		# get_items respects User Permissions and item_group filter
		scoped_items = sales_items_api.get_items(item_group=parent_group)
		scoped_codes = {row["item_code"] for row in scoped_items["data"]}
		self.assertIn(item_a, scoped_codes)
		self.assertNotIn(item_b, scoped_codes)

		search_items = sales_items_api.get_items(search="SIA Group Item A")
		self.assertEqual([row["item_code"] for row in search_items["data"]], [item_a])

	def test_v2_fifo_from_today_and_older_priority_b_with_completed_split(self):
		v2_group = "_Test SIA V2 Group"
		if not frappe.db.exists("Item Group", v2_group):
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": v2_group,
					"parent_item_group": "All Item Groups",
					"is_group": 0,
				}
			).insert()

		v2_item = make_item(
			"_Test SIA V2 Item",
			{"is_stock_item": 1, "stock_uom": "Nos", "item_group": v2_group},
		).name

		# Stock = 120 Nos
		# Today = 2026-12-11
		so_older_1 = self._create_sales_order(
			customer=self.customer_1,
			item_code=v2_item,
			qty=20,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-01",
			delivery_date="2026-12-08",
		)
		so_older_2 = self._create_sales_order(
			customer=self.customer_2,
			item_code=v2_item,
			qty=50,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-02",
			delivery_date="2026-12-09",
		)
		so_today = self._create_sales_order(
			customer=self.customer_1,
			item_code=v2_item,
			qty=100,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-11",
			delivery_date="2026-12-11",
		)
		so_future = self._create_sales_order(
			customer=self.customer_2,
			item_code=v2_item,
			qty=50,
			warehouse=self.warehouse_1,
			transaction_date="2026-12-11",
			delivery_date="2026-12-15",
		)
		self._upsert_bin(v2_item, self.warehouse_1, actual_qty=120, projected_qty=-100)

		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 11) if not a else frappe.utils.getdate(*a),
		):
			# 1. from_today=1: simple FIFO across >= today (today takes 100, future gets remaining 20 & is short 30)
			today_completed = sales_items_api.get_sales_order_items_v2(
				company=self.company,
				item_code=v2_item,
				from_today=1,
				stock_status="completed",
			)
			self.assertEqual([r["sales_order"] for r in today_completed["data"]], [so_today.name])
			self.assertEqual(today_completed["data"][0]["allocated_qty"], 100.0)
			self.assertEqual(today_completed["data"][0]["shortfall_qty"], 0.0)
			self.assertEqual(today_completed["data"][0]["stock_status"], "completed")

			today_pending = sales_items_api.get_sales_order_items_v2(
				company=self.company,
				item_code=v2_item,
				from_today=1,
				stock_status="pending",
			)
			self.assertEqual([r["sales_order"] for r in today_pending["data"]], [so_future.name])
			self.assertEqual(today_pending["data"][0]["remaining_stock_qty"], 20.0)
			self.assertEqual(today_pending["data"][0]["allocated_qty"], 20.0)
			self.assertEqual(today_pending["data"][0]["shortfall_qty"], 30.0)
			self.assertEqual(today_pending["data"][0]["stock_status"], "pending")

			# Customer filter runs AFTER FIFO so customer_2 still sees customer_1's today allocation
			today_cust2 = sales_items_api.get_sales_order_items_v2(
				company=self.company,
				item_code=v2_item,
				customer=self.customer_2,
				from_today=1,
				stock_status="pending",
			)
			self.assertEqual([r["sales_order"] for r in today_cust2["data"]], [so_future.name])
			self.assertEqual(today_cust2["data"][0]["allocated_qty"], 20.0)
			self.assertEqual(today_cust2["data"][0]["shortfall_qty"], 30.0)

			# 2. from_today=0: Priority B allocation (today=100 -> older_1=20 -> older_2=50 -> future=50),
			#    and returns ONLY delivery_date < today (older_1 & older_2)
			older_completed = sales_items_api.get_sales_order_items_by_item_group_v2(
				item_group=v2_group,
				company=self.company,
				from_today=0,
				stock_status="completed",
			)
			self.assertEqual([r["sales_order"] for r in older_completed["data"]], [so_older_1.name])
			self.assertEqual(older_completed["data"][0]["remaining_stock_qty"], 20.0)
			self.assertEqual(older_completed["data"][0]["allocated_qty"], 20.0)
			self.assertEqual(older_completed["data"][0]["shortfall_qty"], 0.0)

			older_pending = sales_items_api.get_sales_order_items_by_item_group_v2(
				item_group=v2_group,
				company=self.company,
				from_today=0,
				stock_status="pending",
			)
			self.assertEqual([r["sales_order"] for r in older_pending["data"]], [so_older_2.name])
			self.assertEqual(older_pending["data"][0]["remaining_stock_qty"], 0.0)
			self.assertEqual(older_pending["data"][0]["allocated_qty"], 0.0)
			self.assertEqual(older_pending["data"][0]["shortfall_qty"], 50.0)

			older_all = sales_items_api.get_sales_order_items_by_item_group_v2(
				item_group=v2_group,
				company=self.company,
				from_today=0,
				stock_status="all",
			)
			self.assertEqual(
				[(r["sales_order"], r["stock_status"]) for r in older_all["data"]],
				[(so_older_1.name, "completed"), (so_older_2.name, "pending")],
			)

		# 3. Item Group User Permission is enforced on get_sales_order_items_by_item_group_v2
		test_user = "sia-v2-supervisor@example.com"
		if not frappe.db.exists("User", test_user):
			with patch("srv_erp.user_email_verification._check_otp"):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": test_user,
						"first_name": "SIA V2 Supervisor",
						"send_welcome_email": 0,
						"roles": [
							{"role": "Stock User"},
							{"role": "SRV Production Supervisor"},
						],
					}
				).insert()

		# Use an existing Item Group not matching v2_group to verify isolation
		other_group = "_Test SIA V2 Denied Group"
		if not frappe.db.exists("Item Group", other_group):
			frappe.get_doc(
				{
					"doctype": "Item Group",
					"item_group_name": other_group,
					"parent_item_group": "All Item Groups",
					"is_group": 0,
				}
			).insert()
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": test_user,
				"allow": "Item Group",
				"for_value": other_group,
				"apply_to_all_doctypes": 1,
			}
		).insert()

		frappe.set_user(test_user)
		with patch.object(
			sales_items_api,
			"getdate",
			side_effect=lambda *a: date(2026, 12, 11) if not a else frappe.utils.getdate(*a),
		):
			denied_res = sales_items_api.get_sales_order_items_by_item_group_v2(
				item_group=v2_group,
				company=self.company,
				from_today=0,
				stock_status="all",
			)
		self.assertEqual(denied_res["data"], [])
		self.assertEqual(denied_res["pagination"]["total_count"], 0)
