from __future__ import annotations

import hashlib

import frappe
from frappe import _
from frappe.utils import add_days, escape_html, flt, now_datetime, nowdate

NOTIFICATION_TYPE_EMPTY = "Stock Empty Alarm"
NOTIFICATION_TYPE_LOW = "Low Safety Stock"
STOCK_ENTRY_ROUTE = "/app/stock-entry"


def check_safety_stock_levels(item_code: str | None = None) -> dict:
	"""Check active stock items whose total balance is <= safety_stock and persist alerts."""
	alert_date = nowdate()
	checked_at = now_datetime()
	items = get_monitored_items(item_code)

	summary = {
		"alert_date": alert_date,
		"checked_at": str(checked_at),
		"items_checked": len(items),
		"alerts_created": 0,
		"alerts_updated": 0,
		"alerts_resolved": 0,
		"alerts_deleted": 0,
		"alerts": [],
	}

	if items:
		recipients = get_alert_recipients()
		stock_by_item = get_item_stock_map([item.name for item in items])
		for item in items:
			stock = stock_by_item.get(
				item.name,
				{"actual_qty": 0.0, "projected_qty": 0.0, "warehouse_breakdown": "No stock bins"},
			)
			outcome, doc = upsert_safety_stock_alert(
				alert_date=alert_date,
				checked_at=checked_at,
				item=item,
				stock=stock,
			)
			if outcome == "created":
				summary["alerts_created"] += 1
				send_desk_notifications(doc, recipients)
			elif outcome == "updated":
				summary["alerts_updated"] += 1
			elif outcome == "resolved":
				summary["alerts_resolved"] += 1

			if doc and doc.status == "Open":
				summary["alerts"].append(
					{
						"name": doc.name,
						"notification_type": doc.notification_type,
						"item_code": doc.item_code,
						"item_name": doc.item_name,
						"stock_uom": doc.stock_uom,
						"current_stock": doc.current_stock,
						"projected_qty": doc.projected_qty,
						"safety_stock": doc.safety_stock,
						"shortage_qty": doc.shortage_qty,
						"status": doc.status,
						"target_route": doc.target_route,
						"warehouse_breakdown": doc.warehouse_breakdown,
					}
				)

	summary["alerts_deleted"] = cleanup_expired_alerts(
		cutoff_date=add_days(alert_date, -1),
		item_code=item_code,
	)
	return summary


@frappe.whitelist()
def trigger_safety_stock_check(item_code: str | None = None) -> dict:
	"""Whitelisted API endpoint (for Postman/manual testing) to run the safety stock cron job."""
	frappe.has_permission("Safety Stock Alert", "create", throw=True)
	return check_safety_stock_levels(item_code=item_code or None)


def get_notification_type(current_stock: float) -> str:
	return NOTIFICATION_TYPE_EMPTY if flt(current_stock) <= 0 else NOTIFICATION_TYPE_LOW


def get_alert_recipients() -> list[str]:
	enabled_users = set(
		frappe.get_all("User", filters={"enabled": 1, "user_type": "System User"}, pluck="name")
	)
	if not enabled_users:
		return []

	role_users = set(
		frappe.get_all(
			"Has Role",
			filters={"role": ("in", ["System Manager", "Stock Manager"]), "parenttype": "User"},
			pluck="parent",
		)
	)
	return sorted(enabled_users.intersection(role_users))


def send_desk_notifications(alert_doc, recipients: list[str]) -> int:
	if not alert_doc or not recipients:
		return 0

	sent = 0
	subject = _("[{0}] {1}: stock {2:g} {3} (limit {4:g})").format(
		_(alert_doc.notification_type),
		escape_html(alert_doc.item_code),
		flt(alert_doc.current_stock),
		escape_html(alert_doc.stock_uom or ""),
		flt(alert_doc.safety_stock),
	)
	email_content = _(
		"Item {0} ({1}) has {2:g} {3} remaining against Safety Stock {4:g}. Open Stock Entry to replenish."
	).format(
		escape_html(alert_doc.item_code),
		escape_html(alert_doc.item_name or alert_doc.item_code),
		flt(alert_doc.current_stock),
		escape_html(alert_doc.stock_uom or ""),
		flt(alert_doc.safety_stock),
	)

	for user in recipients:
		key = hashlib.sha256(
			f"srv-safety-stock:{alert_doc.alert_key}:{user}".encode()
		).hexdigest()
		if frappe.db.exists("Notification Log", key):
			continue
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"type": "Alert",
				"subject": subject,
				"email_content": email_content,
				"for_user": user,
				"from_user": "Administrator",
				"document_type": "Safety Stock Alert",
				"document_name": alert_doc.name,
				"link": alert_doc.target_route or STOCK_ENTRY_ROUTE,
			}
		).insert(ignore_permissions=True, set_name=key, ignore_if_duplicate=True)
		sent += 1
	return sent


def get_monitored_items(item_code: str | None) -> list[frappe._dict]:
	filters = {
		"disabled": 0,
		"is_stock_item": 1,
		"has_variants": 0,
		"safety_stock": (">", 0),
	}
	if item_code:
		filters["name"] = item_code
	return frappe.get_all(
		"Item",
		filters=filters,
		fields=["name", "item_name", "item_group", "stock_uom", "safety_stock"],
		order_by="name",
	)


def get_item_stock_map(item_codes: list[str]) -> dict[str, dict]:
	if not item_codes:
		return {}

	bin_table = frappe.qb.DocType("Bin")
	rows = (
		frappe.qb.from_(bin_table)
		.select(
			bin_table.item_code,
			bin_table.warehouse,
			bin_table.actual_qty,
			bin_table.projected_qty,
		)
		.where(bin_table.item_code.isin(item_codes))
		.orderby(bin_table.warehouse)
		.run(as_dict=True)
	)

	grouped: dict[str, dict] = {}
	for row in rows:
		entry = grouped.setdefault(
			row.item_code,
			{"actual_qty": 0.0, "projected_qty": 0.0, "warehouses": []},
		)
		actual = flt(row.actual_qty)
		entry["actual_qty"] += actual
		entry["projected_qty"] += flt(row.projected_qty)
		entry["warehouses"].append(f"{row.warehouse}: {actual:g}")

	for entry in grouped.values():
		entry["warehouse_breakdown"] = ", ".join(entry.pop("warehouses")) or "No stock bins"

	return grouped


def upsert_safety_stock_alert(
	*,
	alert_date,
	checked_at,
	item: frappe._dict,
	stock: dict,
):
	current_stock = flt(stock["actual_qty"])
	projected_qty = flt(stock["projected_qty"])
	safety_stock = flt(item.safety_stock)
	is_low = current_stock <= safety_stock
	alert_key = f"{alert_date}:{item.name}"
	existing_name = frappe.db.get_value("Safety Stock Alert", {"alert_key": alert_key}, "name")

	if not is_low and not existing_name:
		return None, None

	notification_type = get_notification_type(current_stock)
	fields = {
		"checked_at": checked_at,
		"current_stock": current_stock,
		"projected_qty": projected_qty,
		"safety_stock": safety_stock,
		"shortage_qty": flt(safety_stock - current_stock) if is_low else 0.0,
		"warehouse_breakdown": stock["warehouse_breakdown"],
		"status": "Open" if is_low else "Resolved",
		"target_route": STOCK_ENTRY_ROUTE,
	}
	if is_low:
		fields["notification_type"] = notification_type

	if existing_name:
		doc = frappe.get_doc("Safety Stock Alert", existing_name)
		doc.update(fields)
		doc.save(ignore_permissions=True)
		return ("updated" if is_low else "resolved"), doc

	doc = frappe.get_doc(
		{
			"doctype": "Safety Stock Alert",
			"alert_key": alert_key,
			"notification_type": notification_type,
			"alert_date": alert_date,
			"item_code": item.name,
			"item_name": item.item_name,
			"item_group": item.item_group,
			"stock_uom": item.stock_uom,
			**fields,
		}
	)
	doc.insert(ignore_permissions=True)
	return "created", doc


def cleanup_expired_alerts(
	cutoff_date: str,
	item_code: str | None = None,
) -> int:
	"""Delete alerts older than yesterday (48-hour window: today + yesterday kept)."""
	filters: dict = {"alert_date": ("<", cutoff_date)}
	if item_code:
		filters["item_code"] = item_code

	old_names = frappe.get_all("Safety Stock Alert", filters=filters, pluck="name")
	if not old_names:
		return 0

	frappe.db.delete(
		"Notification Log",
		{"document_type": "Safety Stock Alert", "document_name": ("in", old_names)},
	)
	frappe.db.delete("Safety Stock Alert", {"name": ("in", old_names)})
	return len(old_names)
