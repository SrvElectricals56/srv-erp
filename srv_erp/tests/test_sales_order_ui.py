import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import call, patch

from srv_erp.selling.sales_order_ui import (
	CURRENT_STOCK_FIELD,
	DESCRIPTION_FIELD,
	NARRATION_FIELD,
	PENDING_QTY_FIELD,
	SHOW_CURRENT_STOCK_SETTING,
	SHOW_PENDING_QTY_SETTING,
	configure_sales_order_current_stock_field,
	configure_sales_order_note_fields,
	configure_sales_order_pending_qty_field,
	get_sales_order_item_stock,
	set_sales_order_ui_defaults,
	sync_sales_order_current_stock_grid_template,
)


class TestSalesOrderUI(TestCase):
	@patch("srv_erp.selling.sales_order_ui.frappe.clear_cache")
	@patch("srv_erp.selling.sales_order_ui.create_custom_fields")
	def test_sales_order_note_fields_are_created_below_discounts(self, create_custom_fields, clear_cache):
		configure_sales_order_note_fields()

		fields = create_custom_fields.call_args.args[0]["Sales Order"]
		self.assertEqual(
			[field["fieldname"] for field in fields],
			["srv_order_notes_section", NARRATION_FIELD, DESCRIPTION_FIELD],
		)
		self.assertEqual(fields[0]["insert_after"], "srv_discounts")
		self.assertEqual(fields[1]["fieldtype"], "Small Text")
		self.assertEqual(fields[2]["fieldtype"], "Text Editor")
		clear_cache.assert_called_once_with(doctype="Sales Order")

	@patch("srv_erp.selling.sales_order_ui.frappe")
	def test_pending_qty_column_is_enabled_by_default(self, frappe):
		frappe.db.get_single_value.side_effect = [None, 0]

		set_sales_order_ui_defaults()

		self.assertEqual(
			frappe.db.get_single_value.call_args_list,
			[
				call("SRV Settings", SHOW_PENDING_QTY_SETTING),
				call("SRV Settings", SHOW_CURRENT_STOCK_SETTING),
			],
		)
		frappe.db.set_single_value.assert_called_once_with("SRV Settings", SHOW_PENDING_QTY_SETTING, 1)

	@patch("srv_erp.selling.sales_order_ui.sync_sales_order_current_stock_grid_template")
	@patch("srv_erp.selling.sales_order_ui.frappe.clear_cache")
	@patch("srv_erp.selling.sales_order_ui.create_custom_fields")
	def test_current_stock_column_is_virtual_and_settings_controlled(
		self, create_custom_fields, clear_cache, sync_grid
	):
		configure_sales_order_current_stock_field(1)

		field = create_custom_fields.call_args.args[0]["Sales Order Item"][0]
		self.assertEqual(field["fieldname"], CURRENT_STOCK_FIELD)
		self.assertEqual((field["is_virtual"], field["hidden"], field["in_list_view"]), (1, 0, 1))
		sync_grid.assert_called_once_with(1)
		clear_cache.assert_called_once_with(doctype="Sales Order Item")

	@patch("srv_erp.selling.sales_order_ui.frappe")
	def test_current_stock_is_calculated_live_across_company_warehouses(self, frappe):
		frappe.session.user = "stock@example.com"
		frappe.has_permission.return_value = True
		frappe.parse_json.return_value = [{"name": "ROW-1", "item_code": "ITEM-1"}]
		frappe.get_all.side_effect = [
			["Stores - S", "Finished Goods - S"],
			[
				SimpleNamespace(item_code="ITEM-1", warehouse="Stores - S", actual_qty=0),
				SimpleNamespace(item_code="ITEM-1", warehouse="Finished Goods - S", actual_qty=148),
			],
		]

		stock = get_sales_order_item_stock.__wrapped__("[]", company="SRV Electricals")

		self.assertEqual(stock, {"ROW-1": 148.0})

	@patch("srv_erp.grid_column_templates.clear_grid_column_template_boot_cache")
	@patch("srv_erp.grid_column_templates.get_grid_column_templates")
	@patch("srv_erp.selling.sales_order_ui.frappe.db.set_single_value")
	def test_sync_current_stock_grid_template_adds_and_removes_column(
		self, set_single_value, get_templates, clear_boot_cache
	):
		get_templates.return_value = {
			"Sales Order": {
				"Sales Order Item": [
					{"fieldname": "item_code", "columns": 2},
					{"fieldname": "qty", "columns": 1},
					{"fieldname": "rate", "columns": 1},
				]
			}
		}

		sync_sales_order_current_stock_grid_template(1)

		saved_json = set_single_value.call_args.args[2]
		cols = json.loads(saved_json)["Sales Order"]["Sales Order Item"]
		self.assertEqual(
			[c["fieldname"] for c in cols],
			["item_code", "qty", CURRENT_STOCK_FIELD, "rate"],
		)
		clear_boot_cache.assert_called_once()

		get_templates.return_value = json.loads(saved_json)
		sync_sales_order_current_stock_grid_template(0)
		disabled_cols = json.loads(set_single_value.call_args.args[2])["Sales Order"][
			"Sales Order Item"
		]
		self.assertEqual([c["fieldname"] for c in disabled_cols], ["item_code", "qty", "rate"])

	@patch("srv_erp.selling.sales_order_ui.frappe.clear_cache")
	@patch("srv_erp.selling.sales_order_ui.frappe.make_property_setter")
	@patch("srv_erp.selling.sales_order_ui.create_custom_fields")
	def test_enabled_pending_qty_column_fits_existing_grid(
		self, create_custom_fields, make_property_setter, clear_cache
	):
		configure_sales_order_pending_qty_field(1)

		field = create_custom_fields.call_args.args[0]["Sales Order Item"][0]
		self.assertEqual(field["fieldname"], PENDING_QTY_FIELD)
		self.assertEqual((field["hidden"], field["in_list_view"], field["columns"]), (0, 1, 1))
		self.assertEqual(
			make_property_setter.call_args_list,
			[
				call(
					{
						"doctype": "Sales Order Item",
						"doctype_or_field": "DocField",
						"fieldname": fieldname,
						"property": "columns",
						"value": 1,
						"property_type": "Int",
					}
				)
				for fieldname in ("delivery_date", "rate")
			],
		)
		clear_cache.assert_called_once_with(doctype="Sales Order Item")

	@patch("srv_erp.selling.sales_order_ui.frappe.clear_cache")
	@patch("srv_erp.selling.sales_order_ui.frappe.make_property_setter")
	@patch("srv_erp.selling.sales_order_ui.create_custom_fields")
	def test_disabled_pending_qty_column_restores_standard_grid_widths(
		self, create_custom_fields, make_property_setter, clear_cache
	):
		configure_sales_order_pending_qty_field(0)

		field = create_custom_fields.call_args.args[0]["Sales Order Item"][0]
		self.assertEqual((field["hidden"], field["in_list_view"]), (1, 0))
		self.assertEqual(
			[setter.args[0]["value"] for setter in make_property_setter.call_args_list],
			[2, 2],
		)
