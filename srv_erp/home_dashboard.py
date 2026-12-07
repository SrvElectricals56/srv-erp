import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

MAX_HOME_BOX_ITEMS = 10
HOME_DASHBOARD_ALLOWED_ROLES = frozenset({"System Manager", "Administrator"})


def can_view_home_dashboard(user: str | None = None) -> bool:
	"""Only Administrator and System Manager roles can access the Home dashboard."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	return bool(HOME_DASHBOARD_ALLOWED_ROLES.intersection(frappe.get_roles(user)))


def add_access_to_boot(bootinfo) -> None:
	bootinfo.home_dashboard_access = bool(can_view_home_dashboard())


CHILD_ITEM_TABLES = {
	"Sales Order Item": "`tabSales Order Item`",
	"Delivery Note Item": "`tabDelivery Note Item`",
}


def _clamp_limit(limit: int) -> int:
	return max(1, min(cint(limit) or MAX_HOME_BOX_ITEMS, MAX_HOME_BOX_ITEMS))


def _get_child_item_counts(child_doctype: str, parent_names: list[str]) -> dict[str, int]:
	"""Return number of child item rows per parent document name."""
	if not parent_names:
		return {}

	table = CHILD_ITEM_TABLES.get(child_doctype)
	if not table:
		frappe.throw(f"Unsupported child doctype: {child_doctype}")

	rows = frappe.db.sql(
		f"""
		SELECT parent, COUNT(name) AS item_count
		FROM {table}
		WHERE parent IN %(names)s
		GROUP BY parent
		""",
		{"names": tuple(parent_names)},
		as_dict=True,
	)
	return {row["parent"]: cint(row["item_count"]) for row in rows}


def get_pending_sales_orders(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` Sales Orders in Pending workflow state."""
	if not frappe.has_permission("Sales Order", "read"):
		return {"allowed": False, "items": []}

	page_len = _clamp_limit(limit)
	orders = frappe.get_list(
		"Sales Order",
		filters=[
			["Sales Order", "workflow_state", "=", "Pending"],
			["Sales Order", "docstatus", "!=", 2],
			["Sales Order", "status", "not in", ["Closed", "Cancelled", "On Hold"]],
		],
		fields=["name", "customer", "customer_name", "transaction_date", "modified"],
		order_by="modified desc, name desc",
		limit_page_length=page_len,
	)

	item_counts = _get_child_item_counts(
		"Sales Order Item", [order["name"] for order in orders]
	)
	items = [
		{
			"name": order["name"],
			"customer": order.get("customer") or "",
			"customer_name": order.get("customer_name") or order.get("customer") or "",
			"item_count": item_counts.get(order["name"], 0),
			"transaction_date": order.get("transaction_date"),
		}
		for order in orders
	]
	return {"allowed": True, "items": items}


def get_low_balance_items(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` open Safety Stock Alert rows for today's date."""
	if not frappe.has_permission("Safety Stock Alert", "read"):
		return {"allowed": False, "items": []}

	page_len = _clamp_limit(limit)
	alerts = frappe.get_list(
		"Safety Stock Alert",
		filters={"alert_date": nowdate(), "status": "Open"},
		fields=[
			"name",
			"item_code",
			"item_name",
			"stock_uom",
			"current_stock",
			"safety_stock",
			"notification_type",
		],
		order_by="current_stock asc, shortage_qty desc, modified desc",
		limit_page_length=page_len,
	)

	items = [
		{
			"name": alert["name"],
			"item_code": alert.get("item_code") or "",
			"item_name": alert.get("item_name") or alert.get("item_code") or "",
			"stock_uom": alert.get("stock_uom") or "",
			"current_stock": flt(alert.get("current_stock")),
			"safety_stock": flt(alert.get("safety_stock")),
			"notification_type": alert.get("notification_type") or "",
		}
		for alert in alerts
	]
	return {"allowed": True, "items": items}


def _get_item_names(item_codes: list[str]) -> dict[str, str]:
	"""Return a mapping of item_code -> item_name using Frappe ORM."""
	unique_codes = list({code for code in item_codes if code})
	if not unique_codes:
		return {}

	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", unique_codes]},
		fields=["name", "item_name"],
		limit_page_length=0,
	)
	return {row["name"]: row.get("item_name") or row["name"] for row in rows}


def get_incoming_stock(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` positive Stock Ledger Entry rows created today."""
	if not frappe.has_permission("Stock Ledger Entry", "read"):
		return {"allowed": False, "items": []}

	page_len = _clamp_limit(limit)
	entries = frappe.get_list(
		"Stock Ledger Entry",
		filters={
			"creation": [">=", f"{nowdate()} 00:00:00"],
			"actual_qty": [">", 0],
			"is_cancelled": 0,
		},
		fields=["name", "item_code", "actual_qty", "stock_uom", "voucher_type", "voucher_no"],
		order_by="creation desc, name desc",
		limit_page_length=page_len,
	)

	item_names = _get_item_names([entry.get("item_code") for entry in entries])
	items = [
		{
			"name": entry["name"],
			"item_code": entry.get("item_code") or "",
			"item_name": item_names.get(entry.get("item_code"), "")
			or entry.get("item_code")
			or "",
			"actual_qty": flt(entry.get("actual_qty")),
			"stock_uom": entry.get("stock_uom") or "",
			"voucher_type": entry.get("voucher_type") or "",
			"voucher_no": entry.get("voucher_no") or "",
		}
		for entry in entries
	]
	return {"allowed": True, "items": items}


def get_dispatch_notes(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` Delivery Notes created today (excluding cancelled and returns)."""
	if not frappe.has_permission("Delivery Note", "read"):
		return {"allowed": False, "items": []}

	page_len = _clamp_limit(limit)
	notes = frappe.get_list(
		"Delivery Note",
		filters={
			"creation": [">=", f"{nowdate()} 00:00:00"],
			"docstatus": ["!=", 2],
			"is_return": 0,
		},
		fields=["name", "customer", "customer_name", "posting_date", "creation"],
		order_by="creation desc, name desc",
		limit_page_length=page_len,
	)

	item_counts = _get_child_item_counts(
		"Delivery Note Item", [note["name"] for note in notes]
	)
	items = [
		{
			"name": note["name"],
			"customer": note.get("customer") or "",
			"customer_name": note.get("customer_name") or note.get("customer") or "",
			"item_count": item_counts.get(note["name"], 0),
			"posting_date": note.get("posting_date"),
		}
		for note in notes
	]
	return {"allowed": True, "items": items}


@frappe.whitelist()
def get_home_dashboard_data() -> dict:
	"""Return data for the top dashboard boxes on the Home workspace."""
	if not can_view_home_dashboard():
		frappe.throw(_("System Manager or Administrator role required."), frappe.PermissionError)

	return {
		"pending_sales_orders": get_pending_sales_orders(),
		"low_balance_items": get_low_balance_items(),
		"incoming_stock": get_incoming_stock(),
		"dispatch": get_dispatch_notes(),
	}
