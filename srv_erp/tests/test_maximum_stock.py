from unittest import TestCase
from unittest.mock import patch

import frappe

from srv_erp.srv_erp.report.maximum_stock_exceeded import maximum_stock_exceeded
from srv_erp.srv_erp.report.stock_balance import stock_balance


class TestMaximumStockExceededReport(TestCase):
	def test_columns(self):
		fieldnames = [column["fieldname"] for column in maximum_stock_exceeded.get_columns()]
		self.assertEqual(
			fieldnames,
			[
				"item_code",
				"item_name",
				"item_group",
				"stock_uom",
				"current_stock",
				"maximum_stock",
				"excess_qty",
			],
		)

	def _items(self):
		return [
			frappe._dict(item_code="A", item_name="A", item_group="G", stock_uom="Nos", maximum_stock=10),
			frappe._dict(item_code="B", item_name="B", item_group="G", stock_uom="Nos", maximum_stock=10),
			frappe._dict(item_code="C", item_name="C", item_group="G", stock_uom="Nos", maximum_stock=10),
		]

	def test_only_exceeded_filters_and_computes_excess(self):
		with (
			patch.object(maximum_stock_exceeded, "get_items_with_maximum_stock", return_value=self._items()),
			patch.object(
				maximum_stock_exceeded,
				"get_current_stock",
				return_value={"A": 25.0, "B": 10.0, "C": 0.0},
			),
		):
			data = maximum_stock_exceeded.get_data(frappe._dict({"only_exceeded": 1}))

		self.assertEqual([row["item_code"] for row in data], ["A"])
		self.assertEqual(data[0]["current_stock"], 25.0)
		self.assertEqual(data[0]["excess_qty"], 15.0)

	def test_all_items_when_only_exceeded_disabled(self):
		with (
			patch.object(maximum_stock_exceeded, "get_items_with_maximum_stock", return_value=self._items()),
			patch.object(
				maximum_stock_exceeded,
				"get_current_stock",
				return_value={"A": 25.0, "B": 10.0, "C": 0.0},
			),
		):
			data = maximum_stock_exceeded.get_data(frappe._dict({"only_exceeded": 0}))

		self.assertEqual([row["item_code"] for row in data], ["A", "B", "C"])
		self.assertEqual(data[0]["excess_qty"], 15.0)
		self.assertEqual(data[1]["excess_qty"], 0.0)
		self.assertEqual(data[2]["excess_qty"], -10.0)


class TestStockBalanceMaximumStock(TestCase):
	def test_columns_inserted_after_balance_qty_and_idempotent(self):
		base = [
			{"fieldname": "item_code"},
			{"fieldname": "bal_qty"},
			{"fieldname": "company"},
		]
		columns = stock_balance.add_maximum_stock_columns(base)
		fieldnames = [column["fieldname"] for column in columns]
		self.assertEqual(fieldnames, ["item_code", "bal_qty", "maximum_stock", "over_max", "company"])
		self.assertEqual(
			[column["fieldname"] for column in stock_balance.add_maximum_stock_columns(columns)],
			fieldnames,
		)

	def test_over_max_uses_item_total_across_rows(self):
		rows = [
			frappe._dict(item_code="A", bal_qty=60.0),
			frappe._dict(item_code="A", bal_qty=60.0),
			frappe._dict(item_code="B", bal_qty=5.0),
		]
		with patch.object(
			stock_balance,
			"get_maximum_stock_map",
			return_value={"A": 100.0, "B": 10.0},
		):
			stock_balance.add_maximum_stock_data(rows)

		self.assertEqual(rows[0]["maximum_stock"], 100.0)
		self.assertEqual(rows[0]["over_max"], 1)
		self.assertEqual(rows[1]["over_max"], 1)
		self.assertEqual(rows[2]["maximum_stock"], 10.0)
		self.assertEqual(rows[2]["over_max"], 0)


class TestStockBalanceDefaultUOM(TestCase):
	def test_default_uom_column_shows_converted_balance_without_changing_stock_uom(self):
		columns = [
			{"fieldname": "item_code"},
			{"fieldname": "stock_uom"},
			{"fieldname": "bal_qty", "convertible": "qty"},
			{"fieldname": "opening_qty", "convertible": "qty"},
		]
		rows = [
			frappe._dict(item_code="BAG-ITEM", stock_uom="PC", bal_qty=329, opening_qty=90),
			frappe._dict(item_code="BOX-ITEM", stock_uom="PC", bal_qty=3000, opening_qty=20),
		]
		conversion_rows = [
			frappe._dict(parent="BAG-ITEM", uom="Bag", conversion_factor=90),
			frappe._dict(parent="BOX-ITEM", uom="Box", conversion_factor=20),
		]

		with patch.object(stock_balance.frappe, "get_all", return_value=conversion_rows):
			stock_balance.apply_default_uom_display(columns, rows)

		self.assertEqual([row.stock_uom for row in rows], ["PC", "PC"])
		self.assertEqual(rows[0].default_uom, f"{329 / 90:g} Bag")
		self.assertEqual(rows[1].default_uom, "150 Box")
		self.assertEqual(rows[0].bal_qty, 329)
		self.assertEqual(rows[0].opening_qty, 90)
		self.assertEqual(rows[1].bal_qty, 3000)
		self.assertEqual(rows[1].opening_qty, 20)

	def test_default_uom_with_stock_factor_one_keeps_quantity(self):
		columns = [{"fieldname": "stock_uom"}, {"fieldname": "bal_qty", "convertible": "qty"}]
		rows = [frappe._dict(item_code="PC-ITEM", stock_uom="PC", bal_qty=25)]

		with patch.object(
			stock_balance.frappe,
			"get_all",
			return_value=[frappe._dict(parent="PC-ITEM", uom="PC", conversion_factor=1)],
		):
			stock_balance.apply_default_uom_display(columns, rows)

		self.assertEqual(rows[0].stock_uom, "PC")
		self.assertEqual(rows[0].default_uom, "25 PC")
		self.assertEqual(rows[0].bal_qty, 25)

	def test_selected_uom_overrides_item_default(self):
		columns = [
			{"fieldname": "stock_uom"},
			{"fieldname": "bal_qty", "convertible": "qty"},
		]
		rows = [frappe._dict(item_code="BAG-ITEM", stock_uom="PC", bal_qty=180)]

		with patch.object(
			stock_balance.frappe,
			"get_all",
			return_value=[frappe._dict(parent="BAG-ITEM", uom="Box", conversion_factor=20)],
		):
			stock_balance.apply_default_uom_display(columns, rows, "Box")

		self.assertEqual(rows[0].stock_uom, "PC")
		self.assertEqual(rows[0].default_uom, "9 Box")
		self.assertEqual(rows[0].bal_qty, 180)

	def test_default_uom_column_is_added_after_stock_uom(self):
		columns = stock_balance.add_default_uom_column(
			[{"fieldname": "item_code"}, {"fieldname": "stock_uom"}, {"fieldname": "bal_qty"}]
		)
		self.assertEqual(
			[column["fieldname"] for column in columns],
			["item_code", "stock_uom", "default_uom", "bal_qty"],
		)

	def test_maximum_stock_columns_do_not_change_default_uom(self):
		columns = stock_balance.add_maximum_stock_columns(
			[{"fieldname": "stock_uom"}, {"fieldname": "bal_qty"}]
		)

		self.assertEqual(
			[column["fieldname"] for column in columns],
			["stock_uom", "bal_qty", "maximum_stock", "over_max"],
		)
