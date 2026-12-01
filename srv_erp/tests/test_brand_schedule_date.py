from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from srv_erp.selling.sales_order import get_next_brand_available_date


class TestBrandScheduleDate(FrappeTestCase):
	def _make_brand(self, days):
		brand_name = f"Test-Schedule-Brand-{frappe.generate_hash(length=6)}"
		doc = frappe.get_doc(
			{
				"doctype": "Brand",
				"brand": brand_name,
				"brand_schedule_date": [{"day_of_month": d} for d in days],
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def test_returns_none_when_brand_or_schedule_is_empty(self):
		self.assertIsNone(get_next_brand_available_date(None))
		self.assertIsNone(get_next_brand_available_date(""))

		brand = self._make_brand([])
		self.assertIsNone(get_next_brand_available_date(brand))

	def test_picks_earliest_day_in_min_date_month(self):
		brand = self._make_brand([25, 5, 23])

		with patch("srv_erp.selling.sales_order.today", return_value="2026-11-30"):
			self.assertEqual(get_next_brand_available_date(brand), "2026-12-23")

	def test_rolls_over_to_next_month_and_year(self):
		brand = self._make_brand([5, 10])

		with patch("srv_erp.selling.sales_order.today", return_value="2026-12-15"):
			self.assertEqual(get_next_brand_available_date(brand), "2027-01-05")

	def test_matches_exact_ten_day_boundary(self):
		brand = self._make_brand([30])

		with patch("srv_erp.selling.sales_order.today", return_value="2026-11-20"):
			self.assertEqual(get_next_brand_available_date(brand), "2026-11-30")

	def test_skips_month_without_day_31(self):
		brand = self._make_brand([31])

		with patch("srv_erp.selling.sales_order.today", return_value="2026-11-20"):
			self.assertEqual(get_next_brand_available_date(brand), "2026-12-31")

	def test_rejects_invalid_day_of_month(self):
		for invalid_day in (0, 32, -1):
			with self.assertRaises(frappe.ValidationError):
				self._make_brand([invalid_day])

	def test_checks_sales_order_read_permission(self):
		with patch("frappe.has_permission", side_effect=frappe.PermissionError) as mock_perm:
			with self.assertRaises(frappe.PermissionError):
				get_next_brand_available_date("AnyBrand")
			mock_perm.assert_called_once_with("Sales Order", "read", throw=True)
