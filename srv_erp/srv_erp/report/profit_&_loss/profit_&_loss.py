import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate


def execute(filters=None):
	if frappe.session.user != "Administrator":
		frappe.throw(_("Only the Administrator account can access this report."), frappe.PermissionError)

	filters = frappe._dict(filters or {})
	validate_filters(filters)
	snapshots = get_snapshots(filters)
	components = get_components([snapshot.name for snapshot in snapshots])
	columns = get_columns()
	data = [get_report_row(snapshot, components.get(snapshot.name, [])) for snapshot in snapshots]
	return columns, data


def validate_filters(filters):
	if filters.get("from_date") and filters.get("to_date"):
		if getdate(filters.from_date) > getdate(filters.to_date):
			frappe.throw(_("From Date cannot be after To Date."))


def get_snapshots(filters):
	conditions = {}
	if filters.get("from_date"):
		conditions["posting_datetime"] = [">=", get_datetime(f"{filters.from_date} 00:00:00")]
	if filters.get("to_date"):
		conditions["posting_datetime"] = [
			"between",
			[
				get_datetime(f"{filters.from_date} 00:00:00")
				if filters.get("from_date")
				else get_datetime("1900-01-01 00:00:00"),
				get_datetime(f"{filters.to_date} 23:59:59"),
			],
		]
	if filters.get("company"):
		conditions["company"] = filters.company
	if filters.get("item_code"):
		conditions["item_code"] = filters.item_code
	if filters.get("source_document_type"):
		conditions["source_document_type"] = filters.source_document_type
	if filters.get("source_status") and filters.source_status != "All":
		conditions["source_status"] = filters.source_status

	return frappe.get_all(
		"Item Expense Snapshot",
		filters=conditions,
		fields=[
			"name",
			"posting_datetime",
			"company",
			"source_document_type",
			"source_document",
			"source_row_type",
			"source_row",
			"item_code",
			"qty",
			"stock_uom",
			"item_expense",
			"cost_status",
			"unit_cost",
			"total_cost",
			"note",
			"source_status",
		],
		order_by="posting_datetime desc, creation desc",
		limit_page_length=0,
	)


def get_components(snapshot_names):
	if not snapshot_names:
		return {}

	components = frappe.get_all(
		"Expenses",
		filters={
			"parent": ["in", snapshot_names],
			"parenttype": "Item Expense Snapshot",
			"parentfield": "components",
		},
		fields=["parent", "exp_name", "exp_type", "exp_amount"],
		order_by="parent asc, idx asc",
		limit_page_length=0,
	)
	grouped = {}
	for component in components:
		grouped.setdefault(component.parent, []).append(component)
	return grouped


def get_report_row(snapshot, components):
	breakdown = "; ".join(
		": ".join(
			part
			for part in (
				" - ".join(value for value in (component.exp_type, component.exp_name) if value),
				f"{flt(component.exp_amount, 6):g}",
			)
			if part
		)
		for component in components
	)
	return {
		"posting_datetime": snapshot.posting_datetime,
		"company": snapshot.company,
		"source_document_type": snapshot.source_document_type,
		"source_document": snapshot.source_document,
		"source_row_type": snapshot.source_row_type,
		"source_row": snapshot.source_row,
		"item_code": snapshot.item_code,
		"qty": snapshot.qty,
		"stock_uom": snapshot.stock_uom,
		"item_expense": snapshot.item_expense,
		"cost_status": snapshot.cost_status,
		"unit_cost": snapshot.unit_cost,
		"total_cost": snapshot.total_cost,
		"components": breakdown,
		"note": snapshot.note,
		"source_status": snapshot.source_status,
	}


def get_columns():
	return [
		{
			"label": _("Posting Date and Time"),
			"fieldname": "posting_datetime",
			"fieldtype": "Datetime",
			"width": 155,
		},
		{
			"label": _("Company"),
			"fieldname": "company",
			"fieldtype": "Link",
			"options": "Company",
			"width": 120,
		},
		{
			"label": _("Voucher Type"),
			"fieldname": "source_document_type",
			"fieldtype": "Link",
			"options": "DocType",
			"width": 150,
		},
		{
			"label": _("Voucher"),
			"fieldname": "source_document",
			"fieldtype": "Dynamic Link",
			"options": "source_document_type",
			"width": 160,
		},
		{
			"label": _("Source Row Type"),
			"fieldname": "source_row_type",
			"fieldtype": "Link",
			"options": "DocType",
			"width": 160,
		},
		{
			"label": _("Source Row"),
			"fieldname": "source_row",
			"fieldtype": "Dynamic Link",
			"options": "source_row_type",
			"width": 160,
		},
		{
			"label": _("Item"),
			"fieldname": "item_code",
			"fieldtype": "Link",
			"options": "Item",
			"width": 150,
		},
		{
			"label": _("Inward Qty"),
			"fieldname": "qty",
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"label": _("Stock UOM"),
			"fieldname": "stock_uom",
			"fieldtype": "Link",
			"options": "UOM",
			"width": 100,
		},
		{
			"label": _("Source Item Expense"),
			"fieldname": "item_expense",
			"fieldtype": "Link",
			"options": "Item Expense",
			"width": 160,
		},
		{
			"label": _("Cost Status"),
			"fieldname": "cost_status",
			"fieldtype": "Data",
			"width": 100,
		},
		{
			"label": _("Manufacturing Cost per Stock UOM"),
			"fieldname": "unit_cost",
			"fieldtype": "Float",
			"width": 160,
		},
		{
			"label": _("Manufacturing Cost Total"),
			"fieldname": "total_cost",
			"fieldtype": "Float",
			"width": 150,
		},
		{
			"label": _("Cost Breakdown"),
			"fieldname": "components",
			"fieldtype": "Data",
			"width": 300,
		},
		{
			"label": _("Note"),
			"fieldname": "note",
			"fieldtype": "Data",
			"width": 220,
		},
		{
			"label": _("Source Status"),
			"fieldname": "source_status",
			"fieldtype": "Data",
			"width": 100,
		},
	]
