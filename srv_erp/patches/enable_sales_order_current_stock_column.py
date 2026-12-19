import frappe

from srv_erp.selling.sales_order_ui import (
	SHOW_CURRENT_STOCK_SETTING,
	configure_sales_order_current_stock_field,
)


def execute():
	frappe.db.set_single_value("SRV Settings", SHOW_CURRENT_STOCK_SETTING, 1)
	configure_sales_order_current_stock_field(1)
