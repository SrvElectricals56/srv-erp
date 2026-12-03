import frappe
from erpnext.stock.get_item_details import get_conversion_factor
from frappe import _
from frappe.utils import flt, get_datetime


SOURCE_ROW_DOCTYPES = {
	"Stock Entry": "Stock Entry Detail",
	"Purchase Receipt": "Purchase Receipt Item",
	"Stock Reconciliation": "Stock Reconciliation Item",
}


def get_inward_rows(doc):
	for row in doc.get("items") or []:
		if doc.doctype == "Stock Entry":
			if not row.t_warehouse or row.s_warehouse:
				continue
			qty = row.transfer_qty if row.transfer_qty is not None else row.qty
		elif doc.doctype == "Purchase Receipt":
			qty = row.stock_qty
		elif doc.doctype == "Stock Reconciliation":
			qty = flt(row.qty) - flt(row.current_qty)
		else:
			continue

		qty = flt(qty)
		if qty > 0 and row.item_code:
			yield row, qty


def get_item_expense(item_code):
	expense_item_code = frappe.get_cached_value("Item", item_code, "variant_of") or item_code
	matches = frappe.get_all(
		"Item Expense",
		filters={"item_code": expense_item_code},
		fields=["name"],
		limit_page_length=2,
	)
	if not matches:
		return None
	if len(matches) > 1:
		frappe.throw(
			_("More than one Item Expense exists for item {0}. Keep only one record per item.").format(
				expense_item_code
			)
		)
	return frappe.get_doc("Item Expense", matches[0].name)


def calculate_costs(item_expense, inward_qty, conversion_factor):
	template_qty = flt(item_expense.qty)
	if template_qty <= 0:
		return None

	conversion_factor = flt(conversion_factor)
	if conversion_factor <= 0:
		return None

	divisor = template_qty * conversion_factor
	components = []
	template_total = flt(item_expense.total_cost, 6)
	for row in item_expense.get("expense") or []:
		component_total = flt(row.exp_amount, 9)
		amount = flt(component_total / divisor * inward_qty, 6)
		components.append(
			{
				"exp_name": row.exp_name,
				"exp_type": row.exp_type,
				"exp_amount": amount,
			}
		)

	unit_cost = flt(template_total / divisor, 6)
	return {
		"unit_cost": unit_cost,
		"total_cost": flt(unit_cost * inward_qty, 6),
		"components": components,
	}


def get_item_expense_conversion_factor(item_code, expense_uom, stock_uom):
	if expense_uom == stock_uom:
		return 1
	return flt(get_conversion_factor(item_code, expense_uom)["conversion_factor"])


def capture_inward_costs(doc, method=None):
	row_doctype = SOURCE_ROW_DOCTYPES.get(doc.doctype)
	if not row_doctype:
		return

	for row, qty in get_inward_rows(doc):
		source_row_key = f"{row_doctype}:{row.name}"
		if frappe.db.exists("Item Expense Snapshot", {"source_row_key": source_row_key}):
			continue

		item_expense = get_item_expense(row.item_code)
		snapshot_data = {
			"doctype": "Item Expense Snapshot",
			"source_row_key": source_row_key,
			"source_document_type": doc.doctype,
			"source_document": doc.name,
			"source_row_type": row_doctype,
			"source_row": row.name,
			"posting_datetime": get_datetime(
				f"{doc.posting_date} {doc.posting_time or '00:00:00'}"
			),
			"company": doc.company,
			"item_code": row.item_code,
			"qty": qty,
			"stock_uom": row.stock_uom
			or frappe.get_cached_value("Item", row.item_code, "stock_uom"),
			"source_status": "Active",
			"cost_status": "Missing",
		}

		if not item_expense:
			snapshot_data["note"] = _(
				"No Item Expense record exists for this item or its template."
			)
		elif flt(item_expense.qty) <= 0:
			snapshot_data["note"] = _("The selected Item Expense must have a quantity greater than zero.")
		elif not item_expense.uom:
			snapshot_data["note"] = _("The selected Item Expense must specify a UOM.")
		else:
			stock_uom = snapshot_data["stock_uom"]
			conversion_factor = get_item_expense_conversion_factor(
				row.item_code, item_expense.uom, stock_uom
			)
			costs = calculate_costs(item_expense, qty, conversion_factor)
			if costs is None:
				snapshot_data["note"] = _(
					"The Item Expense UOM cannot be converted to the item's Stock UOM."
				)
			else:
				snapshot_data.update(
					{
						"item_expense": item_expense.name,
						"cost_status": "Captured",
						"unit_cost": costs["unit_cost"],
						"total_cost": costs["total_cost"],
						"components": costs["components"],
					}
				)

		frappe.get_doc(snapshot_data).insert(ignore_permissions=True)


def cancel_inward_cost_snapshots(doc, method=None):
	for snapshot in frappe.get_all(
		"Item Expense Snapshot",
		filters={
			"source_document_type": doc.doctype,
			"source_document": doc.name,
			"source_status": "Active",
		},
		pluck="name",
	):
		frappe.db.set_value(
			"Item Expense Snapshot",
			snapshot,
			"source_status",
			"Cancelled",
			update_modified=False,
		)
