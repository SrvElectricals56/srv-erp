from unittest import TestCase
from unittest.mock import patch

import frappe

from srv_erp.selling.sales_order_discount import (
	CUSTOM_DISCOUNT_FIELD,
	ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD,
	ERP_APPLY_DISCOUNT_ON_FIELD,
	ERP_DISCOUNT_AMOUNT_FIELD,
	LEGACY_ORDER_DISCOUNT_FIELD,
	ORDER_DISCOUNT_BREAKDOWN_FIELD,
	ORDER_DISCOUNT_DETAIL_DOCTYPE,
	ORDER_DISCOUNT_SECTION_FIELD,
	ORDER_DISCOUNT_TABLE_FIELD,
	ORDER_DISCOUNT_TOTAL_FIELD,
	SALE_DISCOUNT_FIELD,
	apply_sales_order_rate_discount,
	configure_sales_order_discount_table,
	merge_discount_into_item_grid_columns,
	validate_sales_order_discounts,
)


class SalesOrderDiscountRow(frappe._dict):
	def precision(self, fieldname):
		return 2


class TestSalesOrderDiscount(TestCase):
	def setUp(self):
		# Pure calculation checks should not need System Settings from a database.
		rounding = patch("frappe.get_system_settings", return_value="Commercial Rounding")
		rounding.start()
		self.addCleanup(rounding.stop)

	def test_sales_order_discount_percentage_must_be_between_zero_and_hundred(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				"items": [
					SalesOrderDiscountRow(
						{
							"idx": 1,
							"srv_discount_percentage": 101,
						}
					)
				],
			}
		)

		with (
			patch("srv_erp.selling.discounts.rate._", side_effect=lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			self.assertRaises(frappe.ValidationError),
		):
			validate_sales_order_discounts(doc)

	def test_item_sale_discount_must_be_between_zero_and_hundred(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				"items": [
					SalesOrderDiscountRow(
						{
							"idx": 1,
							SALE_DISCOUNT_FIELD: 105,
						}
					)
				],
			}
		)

		with (
			patch("srv_erp.selling.discounts.rate._", side_effect=lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			self.assertRaises(frappe.ValidationError),
		):
			validate_sales_order_discounts(doc)

	def test_item_sale_discount_reduces_rate_before_totaling_and_does_not_compound(self):
		row = SalesOrderDiscountRow(
			{
				"idx": 1,
				"rate": 100,
				SALE_DISCOUNT_FIELD: 10,
			}
		)

		self.assertTrue(apply_sales_order_rate_discount(row))
		self.assertEqual(row.rate, 90)
		self.assertEqual(row.srv_rate_before_discount, 100)
		self.assertEqual(row.srv_last_sale_discount_percentage, 10)

		self.assertFalse(apply_sales_order_rate_discount(row))
		self.assertEqual(row.rate, 90)
		self.assertEqual(row.srv_rate_before_discount, 100)

		row[SALE_DISCOUNT_FIELD] = 0
		self.assertTrue(apply_sales_order_rate_discount(row))
		self.assertEqual(row.rate, 100)
		self.assertEqual(row.srv_rate_before_discount, 0)
		self.assertEqual(row.srv_last_sale_discount_percentage, 0)

	def test_item_sale_discount_and_srv_discount_cascade_without_compounding(self):
		row = SalesOrderDiscountRow(
			{
				"idx": 1,
				"rate": 100,
				CUSTOM_DISCOUNT_FIELD: 10,
				SALE_DISCOUNT_FIELD: 10,
			}
		)

		self.assertTrue(apply_sales_order_rate_discount(row))
		self.assertEqual(row.rate, 81)
		self.assertEqual(row.srv_rate_before_discount, 100)
		self.assertEqual(row.srv_last_discount_percentage, 10)
		self.assertEqual(row.srv_last_sale_discount_percentage, 10)

		self.assertFalse(apply_sales_order_rate_discount(row))
		self.assertEqual(row.rate, 81)

	def test_sales_order_discount_percentage_applies_on_current_rate(self):
		row = SalesOrderDiscountRow(
			{
				"idx": 1,
				"rate": 200,
				"srv_discount_percentage": 10,
			}
		)

		apply_sales_order_rate_discount(row)

		self.assertEqual(row.rate, 180)
		self.assertEqual(row.srv_rate_before_discount, 200)
		self.assertEqual(row.srv_last_discount_percentage, 10)

	def test_sales_order_without_srv_discount_does_not_recalculate_totals(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				"items": [
					SalesOrderDiscountRow(
						{
							"idx": 1,
							"rate": 100,
							"discount_percentage": 10,
						}
					)
				],
			}
		)

		validate_sales_order_discounts(doc)

		self.assertFalse(doc.taxes_recalculated)

	def test_sales_order_discount_does_not_compound_on_reapply(self):
		row = SalesOrderDiscountRow(
			{
				"idx": 1,
				"rate": 180,
				"srv_discount_percentage": 10,
				"srv_rate_before_discount": 200,
				"srv_last_discount_percentage": 10,
			}
		)

		apply_sales_order_rate_discount(row)

		self.assertEqual(row.rate, 180)
		self.assertEqual(row.srv_rate_before_discount, 200)

	def test_sales_order_valid_discount_is_allowed(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				"items": [
					SalesOrderDiscountRow(
						{
							"idx": 1,
							"rate": 100,
							"srv_discount_percentage": 10,
						}
					)
				],
			}
		)

		validate_sales_order_discounts(doc)

	def test_discount_waits_for_item_rate(self):
		row = SalesOrderDiscountRow(rate=0, price_list_rate=100, srv_discount_percentage=10)
		self.assertFalse(apply_sales_order_rate_discount(row))
		self.assertIsNone(row.srv_last_discount_percentage)
		row.rate = 100
		apply_sales_order_rate_discount(row)
		self.assertEqual(row.rate, 90)

	def test_loading_zero_preserves_known_base_rate(self):
		row = SalesOrderDiscountRow(
			rate=0,
			price_list_rate=100,
			srv_discount_percentage=10,
			srv_rate_before_discount=100,
			srv_last_discount_percentage=10,
		)
		apply_sales_order_rate_discount(row)
		self.assertEqual(row.rate, 90)
		self.assertEqual(row.srv_rate_before_discount, 100)

	def test_discount_table_cascades_discounts_and_syncs_erp_discount(self):
		item = SalesOrderDiscountRow(idx=1, rate=100)
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				LEGACY_ORDER_DISCOUNT_FIELD: 0,
				ORDER_DISCOUNT_TOTAL_FIELD: 0,
				ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD: 0,
				ERP_APPLY_DISCOUNT_ON_FIELD: "",
				ORDER_DISCOUNT_TABLE_FIELD: [
					SalesOrderDiscountRow(idx=1, discount_percentage=10),
					SalesOrderDiscountRow(idx=2, discount_percentage=10),
				],
				"items": [item],
				"grand_total": 100,
			}
		)

		validate_sales_order_discounts(doc)

		self.assertEqual(doc[LEGACY_ORDER_DISCOUNT_FIELD], 19)
		self.assertEqual(doc[ORDER_DISCOUNT_TOTAL_FIELD], 19)
		self.assertEqual(doc[ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD], 19)
		self.assertEqual(doc[ERP_APPLY_DISCOUNT_ON_FIELD], "Grand Total")
		self.assertIsNone(item.srv_discount_percentage)
		self.assertEqual(item.rate, 100)
		self.assertTrue(doc.taxes_recalculated)

	def test_discount_table_cascades_sixty_and_fifty_to_eighty_percent(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				LEGACY_ORDER_DISCOUNT_FIELD: 0,
				ORDER_DISCOUNT_TOTAL_FIELD: 0,
				ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD: 0,
				ERP_APPLY_DISCOUNT_ON_FIELD: "Grand Total",
				ORDER_DISCOUNT_TABLE_FIELD: [
					SalesOrderDiscountRow(idx=1, discount_percentage=60),
					SalesOrderDiscountRow(idx=2, discount_percentage=50),
				],
				"items": [],
				"grand_total": 100,
			}
		)

		validate_sales_order_discounts(doc)

		self.assertEqual(doc[ORDER_DISCOUNT_TOTAL_FIELD], 80)
		self.assertEqual(doc[ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD], 80)
		self.assertTrue(doc.taxes_recalculated)

	def test_discount_table_row_cannot_exceed_one_hundred(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				ORDER_DISCOUNT_TABLE_FIELD: [
					SalesOrderDiscountRow(idx=1, discount_percentage=101),
				],
				"items": [],
			}
		)

		with (
			patch("srv_erp.selling.discounts.order_table._", side_effect=lambda message: message),
			patch("frappe.throw", side_effect=frappe.ValidationError),
			self.assertRaises(frappe.ValidationError),
		):
			validate_sales_order_discounts(doc)

	def test_clearing_discount_table_clears_erp_discount_amount(self):
		doc = SalesOrderDiscountDoc(
			{
				"doctype": "Sales Order",
				LEGACY_ORDER_DISCOUNT_FIELD: 19,
				ORDER_DISCOUNT_TOTAL_FIELD: 19,
				ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD: 19,
				ERP_DISCOUNT_AMOUNT_FIELD: 19,
				ORDER_DISCOUNT_TABLE_FIELD: [],
				"items": [],
			}
		)

		validate_sales_order_discounts(doc)

		self.assertEqual(doc[ORDER_DISCOUNT_TOTAL_FIELD], 0)
		self.assertEqual(doc[ERP_ADDITIONAL_DISCOUNT_PERCENTAGE_FIELD], 0)
		self.assertEqual(doc[ERP_DISCOUNT_AMOUNT_FIELD], 0)
		self.assertTrue(doc.taxes_recalculated)

	def test_item_grid_template_keeps_columns_and_adds_both_discount_fields(self):
		columns = merge_discount_into_item_grid_columns(
			[
				{"fieldname": "item_code", "columns": 2},
				{"fieldname": "qty", "columns": 1},
				{"fieldname": "uom", "columns": 1},
				{"fieldname": "stock_qty", "columns": 1},
				{"fieldname": "rate", "columns": 1},
				{"fieldname": "stock_uom_rate", "columns": 1},
			]
		)

		self.assertEqual(
			[column["fieldname"] for column in columns],
			[
				"item_code",
				"qty",
				"uom",
				"stock_qty",
				"rate",
				CUSTOM_DISCOUNT_FIELD,
				SALE_DISCOUNT_FIELD,
				"stock_uom_rate",
			],
		)

	def test_discount_table_is_open_above_order_notes_and_hides_legacy_field(self):
		with (
			patch(
				"frappe.custom.doctype.custom_field.custom_field.create_custom_fields"
			) as create_custom_fields,
			patch(
				"srv_erp.selling.discounts.order_table.frappe.db.exists",
				return_value="Sales Order-custom_discount__as_per_list",
			),
			patch("srv_erp.selling.discounts.order_table.frappe.db.set_value") as set_value,
			patch("srv_erp.selling.discounts.order_table.frappe.clear_cache"),
		):
			configure_sales_order_discount_table()

		fields = create_custom_fields.call_args.args[0]["Sales Order"]
		self.assertEqual(
			[field["fieldname"] for field in fields],
			[
				ORDER_DISCOUNT_SECTION_FIELD,
				ORDER_DISCOUNT_TABLE_FIELD,
				ORDER_DISCOUNT_TOTAL_FIELD,
				ORDER_DISCOUNT_BREAKDOWN_FIELD,
			],
		)
		self.assertEqual(fields[0]["insert_after"], "items")
		self.assertEqual(fields[0]["collapsible_depends_on"], "eval:true")
		self.assertEqual(fields[1]["options"], ORDER_DISCOUNT_DETAIL_DOCTYPE)
		self.assertEqual(fields[2]["insert_after"], "column_break3")
		self.assertEqual(fields[2]["read_only"], 1)
		self.assertEqual(fields[2]["hidden"], 1)
		self.assertEqual(fields[2]["label"], "Effective Discount (%)")
		self.assertEqual(fields[3]["fieldtype"], "HTML")
		self.assertEqual(fields[3]["insert_after"], ORDER_DISCOUNT_TOTAL_FIELD)
		set_value.assert_called_once_with(
			"Custom Field",
			"Sales Order-custom_discount__as_per_list",
			{"hidden": 1, "reqd": 0},
			update_modified=False,
		)


class SalesOrderDiscountDoc(frappe._dict):
	def calculate_taxes_and_totals(self):
		self.taxes_recalculated = True
