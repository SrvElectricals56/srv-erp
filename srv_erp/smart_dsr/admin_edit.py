"""Schema-based inline editing for legacy DSR business fields and child rows."""

import math

import frappe
from frappe.utils import get_datetime, getdate

SCALAR_TYPES = {
	"Data",
	"Link",
	"Select",
	"Int",
	"Float",
	"Currency",
	"Percent",
	"Check",
	"Date",
	"Datetime",
	"Time",
	"Text",
	"Small Text",
	"Long Text",
	"Text Editor",
	"Attach",
	"Attach Image",
}
# Identity, routing and derived values are maintained by Frappe/the DSR calculation service.
EXCLUDED = {
	"smart_dsr",
	"smart_duty",
	"balance_rules_version",
	"amended_from",
	"custom_day",
	"km_travelled",
	"amount_for_travel",
	"total_amount",
	"fuel_quantity",
	"daily_expenses_total",
	"fuel_expenses_total",
	"money_collected_total",
}


def schema(meta, child=False):
	result = []
	for field in meta.fields:
		if field.fieldname in EXCLUDED or field.fieldtype not in SCALAR_TYPES | (
			{"Table"} if not child else set()
		):
			continue
		entry = dict(
			fieldname=field.fieldname,
			label=field.label or field.fieldname,
			fieldtype=field.fieldtype,
			options=field.options,
		)
		if field.fieldtype == "Table":
			entry["columns"] = schema(frappe.get_meta(field.options), child=True)
		result.append(entry)
	return result


def scalar(field, value):
	kind = field["fieldtype"]
	if kind in {"Int", "Float", "Currency", "Percent", "Check"}:
		try:
			number = float(value or 0)
			if not math.isfinite(number) or (kind in {"Int", "Check"} and number != int(number)):
				raise ValueError()
			if kind == "Check" and number not in (0, 1):
				raise ValueError()
			return int(number) if kind in {"Int", "Check"} else number
		except (ValueError, TypeError, OverflowError):
			frappe.throw("Enter a valid " + field["label"])
	if value is None or value == "":
		return None if kind in {"Date", "Datetime", "Link"} else ""
	if not isinstance(value, str) or len(value) > 10000:
		frappe.throw("Enter valid text for " + field["label"])
	if kind == "Select" and value not in (field.get("options") or "").split("\n"):
		frappe.throw("Select a valid " + field["label"])
	if kind == "Date":
		return getdate(value)
	if kind == "Datetime":
		from .api import capture_time

		return capture_time(value)
	return value


def edit(doc, changes, why, request_key):
	from . import admin
	from .admin_permissions import require_admin

	require_admin()
	fields = {field["fieldname"]: field for field in schema(doc.meta)}
	if not changes or not set(changes).issubset(fields):
		frappe.throw(
			"Select editable DSR details. System identifiers and calculated totals are managed automatically."
		)
	before = doc.as_dict()
	closing_target = (
		scalar(fields["closing_balance"], changes["closing_balance"])
		if "closing_balance" in changes
		else None
	)
	for key, value in changes.items():
		field = fields[key]
		if field["fieldtype"] != "Table":
			doc.set(key, scalar(field, value))
			continue
		if not isinstance(value, list) or len(value) > 500:
			frappe.throw("Enter at most 500 rows for " + field["label"])
		columns = {f["fieldname"]: f for f in field["columns"]}
		existing = {row.name for row in doc.get(key) or []}
		clean, seen = [], set()
		for item in value:
			if not isinstance(item, dict) or not set(item).issubset(set(columns) | {"name"}):
				frappe.throw("Invalid row fields for " + field["label"])
			row = {col: scalar(columns[col], val) for col, val in item.items() if col != "name"}
			if item.get("name"):
				if item["name"] not in existing or item["name"] in seen:
					frappe.throw("A child row does not belong to this DSR table.", frappe.PermissionError)
				seen.add(item["name"])
				row["name"] = item["name"]
			clean.append(row)
		doc.set(key, clean)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.flags.ignore_validate_update_after_submit = True
	# Submitted updates must run the same business calculations as draft saves.
	if doc.docstatus == 1:
		doc.validate()
	doc.set_daily_balance()
	if closing_target is not None:
		doc.admin_closing_adjustment = (
			float(doc.get("admin_closing_adjustment") or 0) + closing_target - doc.closing_balance
		)
		doc.set_daily_balance()
	doc.save(ignore_permissions=True)
	return admin.response_audit(
		admin.audit("Administrator edited legacy DSR", doc, before, doc.as_dict(), why, request_key)
	)
