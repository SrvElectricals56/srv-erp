import calendar
import datetime

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, today


def validate_no_pending_sales_order(doc, method=None):
	"""
	Prevent creation of a new Sales Order when the customer
	already has an active Sales Order that is not fully delivered.

	Cancelled Sales Orders are ignored.
	"""

	if not doc.is_new():
		return

	if not doc.customer:
		return

	pending_orders = frappe.get_all(
		"Sales Order",
		filters={
			"customer": doc.customer,
			"docstatus": 1,
			"delivery_status": ["!=", "Fully Delivered"],
		},
		fields=[
			"name",
			"transaction_date",
			"delivery_status",
			"grand_total",
		],
		order_by="transaction_date desc",
		limit=20,
	)

	if not pending_orders:
		return

	order_lines = []

	for order in pending_orders:
		order_lines.append(
			_(
				"{0} — {1} — {2}"
			).format(
				order.name,
				order.transaction_date,
				order.delivery_status,
			)
		)

	frappe.throw(
		_(
			"Cannot create a new Sales Order for <b>{0}</b> because "
			"the customer already has pending Sales Order(s)."
		).format(doc.customer)
		+
		"<br><br>"
		+
		"<br>".join(order_lines)
	)
 
 
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_brand_filtered_items(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters=None,
):
	filters = frappe.parse_json(filters) if filters else {}
	brand = filters.get("brand")

	if not brand:
		return []

	conditions = [
		"COALESCE(NULLIF(iva.attribute_value, ''), i.brand, '') IN (%(brand)s, '')",
		"i.disabled = 0",
	]
	if filters.get("is_sales_item"):
		conditions.append("i.is_sales_item = 1")

	if txt:
		conditions.append("""
			(
				i.name LIKE %(txt)s
				OR i.item_name LIKE %(txt)s
			)
		""")

	return frappe.db.sql(
		f"""
		SELECT DISTINCT
			i.name,
			i.item_name
		FROM `tabItem` i
		LEFT JOIN `tabItem Variant Attribute` iva
			ON i.name = iva.parent
			AND iva.parenttype = 'Item'
			AND iva.attribute = 'Brand'
		WHERE {" AND ".join(conditions)}
		ORDER BY i.name
		LIMIT %(start)s, %(page_len)s
		""",
		{
			"brand": brand,
			"txt": f"%{txt}%",
			"start": cint(start),
			"page_len": cint(page_len),
		},
	) 
 
@frappe.whitelist()
def validate_sales_order_item_brand(item_code, brand):
    if not item_code or not brand:
        return {
            "allowed": True,
            "reason": None,
        }

    variant_brand = frappe.db.get_value(
        "Item Variant Attribute",
        {
            "parent": item_code,
            "parenttype": "Item",
            "attribute": "Brand",
        },
        "attribute_value",
    )

    # Use the Item's Brand when there is no Brand variant attribute.
    variant_brand = variant_brand or frappe.db.get_value("Item", item_code, "brand")

    # Unbranded items are shared by every selected brand.
    if not variant_brand:
        return {
            "allowed": True,
            "reason": None,
        }

    # Item is a Brand variant, so it must match selected Brand.
    if variant_brand == brand:
        return {
            "allowed": True,
            "reason": None,
        }

    return {
        "allowed": False,
        "reason": variant_brand,
    }


@frappe.whitelist()
def get_next_brand_available_date(brand: str | None = None) -> str | None:
	"""Return the earliest recurring monthly date >= today + 10 days for the given Brand."""
	frappe.has_permission("Sales Order", "read", throw=True)

	if not brand:
		return None

	raw_days = frappe.get_all(
		"Brand Schedule Date",
		filters={
			"parent": brand,
			"parenttype": "Brand",
			"parentfield": "brand_schedule_date",
		},
		pluck="day_of_month",
	)
	days = sorted({cint(d) for d in raw_days if 1 <= cint(d) <= 31})
	if not days:
		return None

	min_date = getdate(add_days(today(), 10))
	start_month_index = min_date.year * 12 + (min_date.month - 1)

	# Check up to 12 months ahead so days like 29/30/31 skip shorter months cleanly.
	for offset in range(13):
		year, zero_based_month = divmod(start_month_index + offset, 12)
		month = zero_based_month + 1
		max_day = calendar.monthrange(year, month)[1]

		for day in days:
			if day > max_day:
				continue
			candidate = datetime.date(year, month, day)
			if candidate >= min_date:
				return candidate.isoformat()

	return None
