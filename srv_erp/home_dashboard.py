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


def _get_item_parent_groups(item_codes: list[str]) -> dict[str, str]:
	"""Return a mapping of item_code -> parent item group name (fallback to item_group)."""
	unique_codes = list({code for code in item_codes if code})
	if not unique_codes:
		return {}

	item_rows = frappe.get_all(
		"Item",
		filters={"name": ["in", unique_codes]},
		fields=["name", "item_group"],
		limit_page_length=0,
	)
	item_group_by_code = {
		row["name"]: row.get("item_group") or "" for row in item_rows
	}
	unique_groups = list({grp for grp in item_group_by_code.values() if grp})
	parent_by_group = {}
	if unique_groups:
		group_rows = frappe.get_all(
			"Item Group",
			filters={"name": ["in", unique_groups]},
			fields=["name", "parent_item_group"],
			limit_page_length=0,
		)
		parent_by_group = {
			row["name"]: row.get("parent_item_group") or "" for row in group_rows
		}

	resolved = {}
	for code, item_group in item_group_by_code.items():
		parent_group = parent_by_group.get(item_group) or ""
		if parent_group and parent_group != "All Item Groups":
			resolved[code] = parent_group
		elif item_group:
			resolved[code] = item_group
	return resolved


def get_incoming_stock(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` today's positive Stock Ledger Entries aggregated by parent item group."""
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
		fields=["item_code", "actual_qty", "stock_uom"],
		order_by="creation desc, name desc",
		limit_page_length=0,
	)

	group_by_code = _get_item_parent_groups([entry.get("item_code") for entry in entries])
	aggregated: dict[tuple[str, str], float] = {}
	for entry in entries:
		item_code = entry.get("item_code") or ""
		group_name = group_by_code.get(item_code) or item_code
		if not group_name:
			continue
		uom = entry.get("stock_uom") or ""
		key = (group_name, uom)
		aggregated[key] = aggregated.get(key, 0.0) + flt(entry.get("actual_qty"))

	sorted_rows = sorted(
		aggregated.items(),
		key=lambda row: (-row[1], row[0][0].lower(), row[0][1]),
	)[:page_len]
	items = [
		{
			"name": group_name,
			"item_group": group_name,
			"actual_qty": flt(total_qty),
			"stock_uom": uom,
		}
		for (group_name, uom), total_qty in sorted_rows
	]
	return {"allowed": True, "items": items}


def get_dispatch_notes(limit: int = MAX_HOME_BOX_ITEMS) -> dict:
	"""Return up to `limit` submitted Delivery Notes created today (excluding returns)."""
	if not frappe.has_permission("Delivery Note", "read"):
		return {"allowed": False, "items": []}

	page_len = _clamp_limit(limit)
	notes = frappe.get_list(
		"Delivery Note",
		filters={
			"creation": [">=", f"{nowdate()} 00:00:00"],
			"docstatus": 1,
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
