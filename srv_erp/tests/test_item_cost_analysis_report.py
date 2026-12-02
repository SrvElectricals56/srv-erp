from unittest import TestCase
from unittest.mock import patch

import frappe as frappe_module

from srv_erp.srv_erp.report.item_cost_analysis.item_cost_analysis import get_snapshots


class TestItemCostAnalysisReport(TestCase):
	def test_item_group_and_brand_filter_snapshots_and_sort_by_item_code(self):
		with patch(
			"srv_erp.srv_erp.report.item_cost_analysis.item_cost_analysis.frappe"
		) as mock_frappe:
			mock_frappe.get_all.side_effect = [
				["ITEM-1"],
				[],
			]

			get_snapshots(frappe_module._dict(item_code="ITEM-1", item_group="Lighting", brand="Acme"))

		self.assertEqual(
			mock_frappe.get_all.call_args_list[0].args,
			("Item",),
		)
		self.assertEqual(
			mock_frappe.get_all.call_args_list[0].kwargs["filters"],
			{"item_group": "Lighting", "brand": "Acme", "name": "ITEM-1"},
		)
		self.assertEqual(
			mock_frappe.get_all.call_args_list[1].kwargs["filters"]["item_code"],
			["in", ["ITEM-1"]],
		)
		self.assertEqual(
			mock_frappe.get_all.call_args_list[1].kwargs["order_by"],
			"item_code asc, posting_datetime desc, creation desc",
		)

	def test_no_items_match_group_and_brand(self):
		with patch(
			"srv_erp.srv_erp.report.item_cost_analysis.item_cost_analysis.frappe"
		) as mock_frappe:
			mock_frappe.get_all.return_value = []

			snapshots = get_snapshots(frappe_module._dict(item_group="Lighting", brand="Acme"))

		self.assertEqual(snapshots, [])
		mock_frappe.get_all.assert_called_once()
