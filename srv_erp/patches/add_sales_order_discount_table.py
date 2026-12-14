from srv_erp.selling.sales_order_discount import (
	configure_sales_order_discount_table,
	migrate_legacy_order_discounts,
)


def execute():
	configure_sales_order_discount_table()
	migrate_legacy_order_discounts()
