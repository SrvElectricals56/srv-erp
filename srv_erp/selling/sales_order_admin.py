"""Role-controlled corrections using ERPNext's order item update service."""

import frappe
from frappe import _

from srv_erp.selling.sales_order import validate_sales_order_item_brand

EDIT_APPROVED_ORDER_ROLE = "edit approved order"


def sync_approved_order_profile_role(doc, method=None):
	"""Apply this permission without waiting for Role Profile's background job."""
	allowed = any(row.role == EDIT_APPROVED_ORDER_ROLE for row in doc.roles)
	for user_name in frappe.get_all("User", filters={"role_profile_name": doc.name}, pluck="name"):
		assigned = bool(frappe.db.exists("Has Role", {
			"parent": user_name, "parenttype": "User", "role": EDIT_APPROVED_ORDER_ROLE,
		}))
		if assigned != allowed:
			# User.save copies the saved profile's roles and clears user caches.
			# Use the normal path for both granting and revoking the permission.
			frappe.get_doc("User", user_name).save(ignore_permissions=True)


def ensure_approved_order_edit_role():
	from frappe.permissions import add_permission, update_permission_property

	if not frappe.db.exists("Role", EDIT_APPROVED_ORDER_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": EDIT_APPROVED_ORDER_ROLE, "desk_access": 1}).insert(ignore_permissions=True)
	if not frappe.db.exists("Custom DocPerm", {
		"parent": "Sales Order", "role": EDIT_APPROVED_ORDER_ROLE, "permlevel": 0, "if_owner": 0,
	}):
		add_permission("Sales Order", EDIT_APPROVED_ORDER_ROLE)
	# ERPNext requires create permission when adding or replacing an item row.
	for permission in ("read", "write", "create"):
		update_permission_property("Sales Order", EDIT_APPROVED_ORDER_ROLE, 0, permission, 1)
	frappe.clear_cache(doctype="Sales Order")


@frappe.whitelist(methods=["POST"])
def update_order_items(name, brand, items, modified):
	if frappe.session.user != "Administrator" and EDIT_APPROVED_ORDER_ROLE not in frappe.get_roles():
		frappe.throw(_("The edit approved order role is required to edit approved order items and brand."), frappe.PermissionError)

	from erpnext.controllers.accounts_controller import update_child_qty_rate

	# Serialize corrections and reject a dialog opened before another update.
	frappe.db.sql("select name from `tabSales Order` where name=%s for update", (name,))
	doc = frappe.get_doc("Sales Order", name)
	doc.check_permission("write")
	if doc.docstatus != 1:
		frappe.throw(_("Use the Sales Order form to edit draft orders. Cancelled orders cannot be edited."))
	if str(doc.modified) != str(modified):
		frappe.throw(_("This order has changed. Reload it before editing."), frappe.TimestampMismatchError)
	if not brand or not frappe.db.exists("Brand", brand):
		frappe.throw(_("Select a valid Brand."))

	rows = frappe.parse_json(items)
	if not isinstance(rows, list) or not rows:
		frappe.throw(_("At least one item is required."))
	existing = {row.name: row for row in doc.items}
	seen = set()
	data = []
	for row in rows:
		row = {key: row.get(key) for key in (
			"docname", "item_code", "qty", "rate", "uom", "conversion_factor", "delivery_date"
		)}
		row_name = row.get("docname")
		if row_name:
			if row_name not in existing or row_name in seen:
				frappe.throw(_("Invalid or duplicate order item row."))
			seen.add(row_name)
		if not row.get("item_code"):
			frappe.throw(_("Select an Item for every row."))
		if not validate_sales_order_item_brand(row["item_code"], brand)["allowed"]:
			frappe.throw(_("Item {0} does not belong to the selected brand.").format(row["item_code"]))
		if row_name and existing[row_name].item_code != row["item_code"]:
			# Replacement must delete the original through ERPNext's fulfillment
			# checks and build a new row with fresh item defaults.
			row["docname"] = None
		data.append(row)

	# The update service reloads the parent before calculating totals. Keep the
	# brand change in this same transaction; any validation failure rolls it back.
	old_brand = doc.brand_filter
	doc.db_set("brand_filter", brand, update_modified=False)
	update_child_qty_rate("Sales Order", frappe.as_json(data), name)
	doc.reload()
	doc.add_comment("Info", _("Updated approved order items. Brand: {0} → {1}.").format(old_brand, brand))
	return doc.name
