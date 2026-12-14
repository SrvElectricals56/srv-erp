"""Backward-compatible public API for Sales Order discounts.

Keep this small facade stable because hooks, patches, and integrations import
these names. Implementation details live in focused modules under
``srv_erp.selling.discounts``.
"""

from .constants import *  # noqa: F401,F403
from .grid import (  # noqa: F401
	clear_standard_discount_grid_overrides,
	create_sales_order_item_rate_discount_custom_fields,
	delete_property_setter,
	merge_discount_into_item_grid_columns,
	migrate_existing_rate_discounts,
	set_sales_order_item_discount_grid_columns,
	set_sales_order_item_discount_grid_template,
)
from .order_table import (  # noqa: F401
	configure_sales_order_discount_table,
	get_order_discount_percentage,
	has_document_field,
	migrate_legacy_order_discounts,
	sync_order_discount_table,
)
from .rate import (  # noqa: F401
	apply_sales_order_rate_discount,
	apply_sales_order_rate_discounts,
	get_rate_precision,
	is_previous_discounted_rate,
	set_row_value,
	validate_discount_percentage,
)
from .settings import configure_order_local_discount_defaults  # noqa: F401
from .validation import validate_sales_order_discounts  # noqa: F401
