"""Draft-only save with an explicit response to avoid replacing in-flight edits."""
import json
from datetime import datetime

import frappe
from frappe.desk.form.save import savedocs
from frappe.utils import cint
from srv_erp.selling.sales_order_item_approval import REVIEW_FIELD


@frappe.whitelist(methods=["POST"])
def save_draft(doc, send_for_review=False, origin=None):
	data = frappe.parse_json(doc)
	if data.get("doctype") != "Sales Order" or data.get("docstatus", 0) != 0:
		frappe.throw("Only draft Sales Orders can be autosaved.")
	# Older open forms may still carry an empty creation timestamp after their
	# first background save. Recover that immutable value, leaving modified
	# untouched so concurrent-edit checks remain effective.
	if data.get("name") and not data.get("__islocal") and not data.get("creation"):
		creation = frappe.db.get_value("Sales Order", data["name"], "creation")
		if isinstance(creation, (str, datetime)):
			data["creation"] = str(creation)
	if cint(send_for_review):
		if data.get("workflow_state") != "Pending":
			frappe.throw(frappe._("Only Pending orders can be sent for review."))
		from srv_erp.selling.sales_order_item_approval import (
			has_non_srv_items,
			user_has_sales_order_submitter_role,
		)
		if not user_has_sales_order_submitter_role():
			frappe.throw(frappe._("Only users with the configured Sales Order role may send orders for review."))
		if not has_non_srv_items(data):
			frappe.throw(frappe._("Only non-SRV brand orders need administrator review."))
		# This is a draft Save, never the workflow's Submit/Approve transition.
		data[REVIEW_FIELD] = 1
	else:
		# Persisting edits never counts as the user's explicit handoff.
		data[REVIEW_FIELD] = 0
	# Use the same save path as Desk, including permissions and document hooks.
	message_count = len(frappe.local.message_log)
	savedocs(json.dumps(data), "Save")
	# Tag only this document's queued update; other tabs/users must still
	# receive the normal conflict notification. The originating browser uses
	# the explicit response instead of reacting to its own realtime echo.
	docs = frappe.response.get("docs", [])
	if docs:
		# savedocs includes localname on the parent, but not its serialized
		# children. Return the temporary child IDs too so an in-flight merge
		# can reconnect each editor to its persisted row without duplicating it.
		for fieldname, rows in data.items():
			if not isinstance(rows, list):
				continue
			by_idx = {row.get("idx"): row for row in rows if isinstance(row, dict)}
			for saved_row in docs[0].get(fieldname, []) or []:
				original = by_idx.get(saved_row.get("idx"))
				if original and original.get("__islocal") and original.get("doctype") == saved_row.get("doctype"):
					saved_row["localname"] = original.get("name")
	if isinstance(origin, str) and 0 < len(origin) <= 128 and docs:
		for event, message, _room in getattr(frappe.local, "_realtime_log", []):
			if event == "doc_update" and message.get("doctype") == "Sales Order" and message.get("name") == docs[0].get("name"):
				message["srv_autosave_origin"] = origin
	# Desk appends this success toast after saving. Keep validation messages
	# and errors; suppress only the autosave confirmation.
	messages = frappe.local.message_log
	if len(messages) > message_count:
		last = messages[-1]
		if (
			last.get("message") == frappe._("Saved")
			and last.get("indicator") == "green"
			and last.get("alert")
		):
			messages.pop()
	return {
		"docs": frappe.response.pop("docs", []),
		"docinfo": frappe.response.pop("docinfo", None),
	}
