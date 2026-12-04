import unittest
from unittest.mock import Mock, patch

import frappe
from srv_erp.customer import salesperson_access as access


class TestCustomerSalespersonAccess(unittest.TestCase):
	def test_sales_list_is_scoped_and_missing_mapping_is_empty(self):
		with patch.object(access, "enabled", return_value=True), patch.object(access, "get_mapped_sales_person", return_value="Sales A"), patch.object(frappe, "db", Mock(escape=lambda value: "'" + value + "'")):
			self.assertEqual(access.query("user"), "`tabCustomer`.`sales_person` = 'Sales A'")
		with patch.object(access, "enabled", return_value=True), patch.object(access, "get_mapped_sales_person", return_value=None):
			self.assertEqual(access.query("user"), "1=0")

	def test_other_profiles_keep_normal_permissions(self):
		with patch.object(access, "enabled", return_value=False):
			self.assertEqual(access.query("manager"), "")
			self.assertIsNone(access.permission(Mock(), user="manager"))

	def test_direct_access_to_another_salespersons_customer_is_denied(self):
		doc = Mock(is_new=lambda: False)
		with patch.object(access, "enabled", return_value=True), patch.object(access, "get_mapped_sales_person", return_value="Sales A"):
			doc.get.return_value = "Sales B"
			self.assertFalse(access.permission(doc, user="user", permission_type="read"))
			doc.get.return_value = "Sales A"
			self.assertIsNone(access.permission(doc, user="user", permission_type="read"))

	def test_new_customers_are_assigned_even_with_a_different_supplied_salesperson(self):
		doc = Mock(is_new=lambda: True, sales_person="Sales B")
		with patch.object(access, "enabled", return_value=True), patch.object(access, "get_mapped_sales_person", return_value="Sales A"):
			access.assign_new_customer(doc)
			self.assertEqual(doc.sales_person, "Sales A")

	def test_existing_assignments_are_not_changed(self):
		doc = Mock(is_new=lambda: False, sales_person="Sales B")
		access.assign_new_customer(doc)
		self.assertEqual(doc.sales_person, "Sales B")
