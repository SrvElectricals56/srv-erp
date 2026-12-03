from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from srv_erp.stock.item_expense_snapshot import (
	calculate_costs,
	get_item_expense,
	get_item_expense_conversion_factor,
	get_inward_rows,
)
from srv_erp.srv_erp.doctype.item_expense.item_expense import ItemExpense


class FakeDocument(SimpleNamespace):
	def get(self, fieldname, default=None):
		return getattr(self, fieldname, default)


class TestItemExpenseSnapshot(TestCase):
	def test_item_expense_requires_expense_name(self):
		doc = FakeDocument(
			expense=[SimpleNamespace(idx=2, exp_name="   ", exp_amount=23)],
			item_code=None,
		)
		doc.get = lambda fieldname, default=None: getattr(doc, fieldname, default)

		with patch("srv_erp.srv_erp.doctype.item_expense.item_expense.frappe") as frappe:
			ItemExpense.validate(doc)

		frappe.throw.assert_called_once()
		self.assertIn("Exp. Name", frappe.throw.call_args.args[0])

	def test_item_expense_rejects_variant_items(self):
		doc = FakeDocument(expense=[], item_code="VARIANT-1", name="EXPENSE-1")

		with (
			patch("srv_erp.srv_erp.doctype.item_expense.item_expense.frappe") as frappe,
			patch(
				"srv_erp.srv_erp.doctype.item_expense.item_expense._",
				side_effect=lambda message: message,
			),
		):
			frappe.get_cached_value.return_value = "TEMPLATE-1"
			frappe.db.exists.return_value = False

			ItemExpense.validate(doc)

		frappe.get_cached_value.assert_called_once_with("Item", "VARIANT-1", "variant_of")
		frappe.throw.assert_called_once()
		self.assertIn("TEMPLATE-1", frappe.throw.call_args.args[0])

	def test_item_expense_allows_non_variant_items(self):
		doc = FakeDocument(expense=[], item_code="ITEM-1", name="EXPENSE-1")

		with patch("srv_erp.srv_erp.doctype.item_expense.item_expense.frappe") as frappe:
			frappe.get_cached_value.return_value = None
			frappe.db.exists.return_value = False

			ItemExpense.validate(doc)

		frappe.throw.assert_not_called()

	def test_stock_entry_captures_target_only_rows(self):
		doc = FakeDocument(
			doctype="Stock Entry",
			items=[
				SimpleNamespace(name="OUTPUT", item_code="ITEM-1", s_warehouse=None, t_warehouse="Finished", transfer_qty=3),
				SimpleNamespace(name="TRANSFER", item_code="ITEM-2", s_warehouse="Stores", t_warehouse="Finished", transfer_qty=4),
				SimpleNamespace(name="ISSUE", item_code="ITEM-3", s_warehouse="Stores", t_warehouse=None, transfer_qty=5),
			],
		)

		rows = list(get_inward_rows(doc))

		self.assertEqual([(row.name, qty) for row, qty in rows], [("OUTPUT", 3)])

	def test_purchase_receipt_uses_stock_uom_quantity(self):
		doc = FakeDocument(
			doctype="Purchase Receipt",
			items=[
				SimpleNamespace(name="ROW-1", item_code="ITEM-1", stock_qty=6),
				SimpleNamespace(name="ROW-2", item_code="ITEM-2", stock_qty=0),
			],
		)

		rows = list(get_inward_rows(doc))

		self.assertEqual([(row.name, qty) for row, qty in rows], [("ROW-1", 6)])

	def test_stock_reconciliation_records_only_positive_adjustments(self):
		doc = FakeDocument(
			doctype="Stock Reconciliation",
			items=[
				SimpleNamespace(name="ADD", item_code="ITEM-1", qty=8, current_qty=5),
				SimpleNamespace(name="REMOVE", item_code="ITEM-2", qty=3, current_qty=5),
			],
		)

		rows = list(get_inward_rows(doc))

		self.assertEqual([(row.name, qty) for row, qty in rows], [("ADD", 3)])

	def test_single_current_item_expense_is_used(self):
		with patch("srv_erp.stock.item_expense_snapshot.frappe") as frappe:
			frappe.get_cached_value.return_value = None
			frappe.get_all.return_value = [SimpleNamespace(name="ITEM-EXPENSE-1")]
			frappe.get_doc.return_value = "current-item-expense"

			selected = get_item_expense("ITEM-1")

		self.assertEqual(selected, "current-item-expense")
		frappe.get_cached_value.assert_called_once_with("Item", "ITEM-1", "variant_of")
		frappe.get_doc.assert_called_once_with("Item Expense", "ITEM-EXPENSE-1")

	def test_variant_uses_template_item_expense(self):
		with patch("srv_erp.stock.item_expense_snapshot.frappe") as frappe:
			frappe.get_cached_value.return_value = "TEMPLATE-1"
			frappe.get_all.return_value = [SimpleNamespace(name="TEMPLATE-EXPENSE")]
			frappe.get_doc.return_value = "template-item-expense"

			selected = get_item_expense("VARIANT-1")

		self.assertEqual(selected, "template-item-expense")
		frappe.get_all.assert_called_once_with(
			"Item Expense",
			filters={"item_code": "TEMPLATE-1"},
			fields=["name"],
			limit_page_length=2,
		)
		frappe.get_doc.assert_called_once_with("Item Expense", "TEMPLATE-EXPENSE")

	def test_costs_are_scaled_from_template_uom_to_stock_uom(self):
		item_expense = SimpleNamespace(
			qty=2,
			total_cost=12,
			expense=[
				SimpleNamespace(exp_name="Material", exp_type="Raw Material", exp_amount=10),
				SimpleNamespace(exp_name="Labor", exp_type="General", exp_amount=2),
			],
		)
		item_expense.get = lambda key: getattr(item_expense, key, [])

		costs = calculate_costs(item_expense, inward_qty=12, conversion_factor=6)

		self.assertEqual(costs["unit_cost"], 1)
		self.assertEqual(costs["total_cost"], 12)
		self.assertEqual([component["exp_amount"] for component in costs["components"]], [10, 2])

	def test_cost_per_stock_uom_uses_template_qty_and_conversion_factor(self):
		item_expense = SimpleNamespace(
			qty=4,
			total_cost=500,
			expense=[SimpleNamespace(exp_name="Material", exp_type="Raw Material", exp_amount=500)],
		)
		item_expense.get = lambda key: getattr(item_expense, key, [])

		costs = calculate_costs(item_expense, inward_qty=25, conversion_factor=10)

		self.assertEqual(costs["unit_cost"], 12.5)
		self.assertEqual(costs["total_cost"], 312.5)
		self.assertEqual(costs["components"][0]["exp_amount"], 312.5)

	def test_unit_cost_uses_item_expense_total_cost(self):
		item_expense = SimpleNamespace(
			qty=2,
			total_cost=18,
			expense=[SimpleNamespace(exp_name="Material", exp_type="Raw Material", exp_amount=12)],
		)
		item_expense.get = lambda key: getattr(item_expense, key, [])

		costs = calculate_costs(item_expense, inward_qty=12, conversion_factor=6)

		self.assertEqual(costs["unit_cost"], 1.5)
		self.assertEqual(costs["total_cost"], 18)
		self.assertEqual(costs["components"][0]["exp_amount"], 12)

	def test_expense_conversion_uses_erpnext_item_and_uom_conversion(self):
		with patch("srv_erp.stock.item_expense_snapshot.get_conversion_factor") as get_conversion:
			get_conversion.return_value = {"conversion_factor": 10}

			conversion_factor = get_item_expense_conversion_factor(
				"VARIANT-1", "Box", "Nos"
			)

		self.assertEqual(conversion_factor, 10)
		get_conversion.assert_called_once_with("VARIANT-1", "Box")
