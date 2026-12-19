from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_months, cint, cstr, nowdate

SALES_ORDER = "Sales Order"

ENABLE_SETTING = "enable_sales_order_item_approval"
LOOKBACK_MONTHS_SETTING = "sales_order_item_history_months"
SUBMITTER_ROLE_SETTING = "sales_order_item_approver_role"
# Keep the old name as an alias because existing callers/tests and the stored
# SRV Settings field use this key. The setting now selects who may submit/request.
APPROVER_ROLE_SETTING = SUBMITTER_ROLE_SETTING
ALLOW_FIRST_ORDER_SETTING = "allow_first_sales_order_without_history"
ALLOW_SELF_APPROVAL_SETTING = "allow_sales_order_item_requester_self_approval"
DEFAULT_LOOKBACK_MONTHS = 12
DEFAULT_SUBMITTER_ROLE = "Sales Manager"
DEFAULT_APPROVER_ROLE = DEFAULT_SUBMITTER_ROLE
ADMIN_APPROVER_ROLE = "System Manager"

# Per-row truth: does this Sales Order Item need approval because the customer
# has not bought it within the history window?
ITEM_APPROVAL_FIELD = "custom_item_requires_approval"
# Document-level approval flag, set by the approval workflow transition.
APPROVED_FIELD = "custom_sales_order_item_approved"
# Derived parent scalar: `any(row.custom_item_requires_approval)`. Written on
# every save so approvers can filter for orders holding new items; the child
# rows remain the source of truth.
APPROVAL_REQUIRED_FIELD = "custom_items_require_approval"
# Display-only HTML pill on the parent, derived from the child rows on every save.
APPROVAL_SUMMARY_FIELD = "custom_item_approval_summary"
# Derived count of open Approved Sales Orders for the customer.
CUSTOMER_APPROVED_ORDER_COUNT_FIELD = "custom_customer_approved_order_count"
MAX_APPROVED_ORDERS_PER_CUSTOMER = 2
REVIEW_FIELD = "custom_order_sent_for_review"

SALES_ORDER_ITEM = "Sales Order Item"

WORKFLOW_STATE_FIELD = "workflow_state"
WORKFLOW_NAME = "Sales Order Item Approval"

STATE_PENDING = "Pending"
STATE_APPROVED = "Approved"
STATE_REJECTED = "Rejected"
STATE_CANCELLED = "Cancelled"

ACTION_SEND_FOR_APPROVAL = "Send for Approval"
ACTION_APPROVE = "Approve"
ACTION_REJECT = "Reject"
ACTION_CANCEL = "Cancel"
ACTION_SUBMIT = "Submit"


def get_submitter_role() -> str:
	return frappe.db.get_single_value("SRV Settings", SUBMITTER_ROLE_SETTING) or DEFAULT_SUBMITTER_ROLE


def user_has_sales_order_submitter_role(user=None) -> bool:
	"""Check whether a user has the configured Sales Order submitter role."""
	user = user or frappe.session.user
	return user == "Administrator" or get_submitter_role() in frappe.get_roles(user)


def user_is_sales_order_admin(user=None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or ADMIN_APPROVER_ROLE in frappe.get_roles(user)


def has_non_srv_items(doc) -> bool:
	return doc.get("brand_filter") != "SRV"


def validate_sales_order_brand_approval(doc, method=None):
	"""Require the configured role for SRV submit; admins submit approved OEM orders."""
	if has_non_srv_items(doc):
		if user_is_sales_order_admin():
			return
		frappe.throw(
			_("Non-SRV Sales Orders must be approved by a user with the {0} role.").format(
				frappe.bold(ADMIN_APPROVER_ROLE)
			),
			frappe.PermissionError,
		)
	if not user_has_sales_order_submitter_role():
		frappe.throw(
			_("Only users with the {0} role may submit SRV Sales Orders.").format(
				frappe.bold(get_submitter_role())
			),
			frappe.PermissionError,
		)


def get_customer_approved_orders(customer: str | None, exclude_order: str | None = None) -> list[dict]:
	"""Return open Approved Sales Orders for `customer` (excluding Closed, Complete, Cancelled, Pending)."""
	if not customer:
		return []

	params: dict = {"customer": customer}
	exclude_clause = ""
	if exclude_order:
		exclude_clause = "AND name != %(exclude_order)s"
		params["exclude_order"] = exclude_order

	workflow_clause = ""
	if frappe.db.has_column(SALES_ORDER, WORKFLOW_STATE_FIELD):
		workflow_clause = f"AND IFNULL({WORKFLOW_STATE_FIELD}, '') IN ('', %(approved_state)s)"
		params["approved_state"] = STATE_APPROVED

	return frappe.db.sql(
		f"""
		SELECT name, transaction_date, grand_total, status, delivery_status
		FROM `tabSales Order`
		WHERE customer = %(customer)s
			AND docstatus = 1
			AND IFNULL(status, '') NOT IN ('Closed', 'Cancelled', 'Completed')
			AND IFNULL(delivery_status, '') != 'Fully Delivered'
			{workflow_clause}
			{exclude_clause}
		ORDER BY transaction_date DESC, creation DESC
		""",
		params,
		as_dict=True,
	)


def validate_customer_approved_order_count(doc, method=None):
	"""Keep the derived open Approved order count current on draft saves."""
	if cint(doc.get("docstatus")) != 0:
		return

	existing = get_customer_approved_orders(doc.get("customer"), exclude_order=doc.get("name"))
	doc.set(CUSTOMER_APPROVED_ORDER_COUNT_FIELD, len(existing))


def validate_customer_approved_order_limit(doc, method=None):
	"""Enforce customer-level open Approved Sales Order limits on submission."""
	existing = get_customer_approved_orders(doc.get("customer"), exclude_order=doc.get("name"))
	count = len(existing)
	doc.set(CUSTOMER_APPROVED_ORDER_COUNT_FIELD, count)

	if count >= MAX_APPROVED_ORDERS_PER_CUSTOMER:
		order_list = ", ".join(row["name"] for row in existing[:5])
		frappe.throw(
			_(
				"Cannot create more than 2 approved Sales Orders for {0}. Existing approved order(s): {1}."
			).format(frappe.bold(doc.get("customer")), order_list),
			frappe.ValidationError,
		)

	if count >= 1 and not (
		user_has_sales_order_submitter_role() or user_is_sales_order_admin()
	):
		frappe.throw(
			_("An existing approved order requires the {0} role to submit another order.").format(
				frappe.bold(get_submitter_role())
			),
			frappe.PermissionError,
		)


@frappe.whitelist()
def get_customer_approved_order_status(
	customer: str | None = None, order_name: str | None = None
) -> dict:
	"""Return live open Approved order count and accessible links for a customer."""
	if frappe.session.user == "Guest" or not frappe.has_permission(SALES_ORDER, "read"):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	existing = get_customer_approved_orders(customer, exclude_order=order_name)
	count = len(existing)

	if (
		order_name
		and frappe.db.exists(SALES_ORDER, order_name)
		and cint(frappe.db.get_value(SALES_ORDER, order_name, "docstatus")) == 0
		and frappe.db.has_column(SALES_ORDER, CUSTOMER_APPROVED_ORDER_COUNT_FIELD)
		and cint(frappe.db.get_value(SALES_ORDER, order_name, CUSTOMER_APPROVED_ORDER_COUNT_FIELD))
		!= count
	):
		frappe.db.set_value(
			SALES_ORDER,
			order_name,
			CUSTOMER_APPROVED_ORDER_COUNT_FIELD,
			count,
			update_modified=False,
		)

	is_admin = frappe.session.user == "Administrator"
	can_approve = user_is_sales_order_admin()
	visible_orders = []
	for row in existing:
		if can_approve or frappe.has_permission(SALES_ORDER, "read", doc=row["name"]):
			visible_orders.append(
				{
					"name": row["name"],
					"transaction_date": cstr(row.get("transaction_date") or ""),
					"grand_total": row.get("grand_total"),
				}
			)

	return {
		"count": count,
		"is_admin": is_admin,
		"can_approve": can_approve,
		"orders": visible_orders,
	}


def is_enabled() -> bool:
	return bool(cint(frappe.db.get_single_value("SRV Settings", ENABLE_SETTING)))


def get_lookback_months() -> int:
	value = frappe.db.get_single_value("SRV Settings", LOOKBACK_MONTHS_SETTING)
	return DEFAULT_LOOKBACK_MONTHS if value in (None, "") else cint(value)


def allow_first_order_without_history() -> bool:
	return bool(cint(frappe.db.get_single_value("SRV Settings", ALLOW_FIRST_ORDER_SETTING)))


def is_self_approval_allowed() -> bool:
	"""Whether a requester may approve their own Sales Order."""
	return bool(
		cint(frappe.db.get_single_value("SRV Settings", ALLOW_SELF_APPROVAL_SETTING))
	)


def add_sales_order_item_approval_to_boot(bootinfo):
	bootinfo.srv_erp_sales_order_item_approval = {
		"enabled": is_enabled(),
		"allow_self_approval": is_self_approval_allowed(),
		"submitter_role": get_submitter_role(),
		"approver_role": ADMIN_APPROVER_ROLE,
	}


def get_approver_role() -> str:
	"""Compatibility helper; workflow approvals are reserved for admins."""
	return ADMIN_APPROVER_ROLE


def customer_has_order_history(customer: str) -> bool:
	if not customer:
		return False
	return bool(
		frappe.db.exists(
			"Sales Order",
			{"customer": customer, "docstatus": 1},
		)
	)


def get_customer_item_history(customer: str, lookback_months: int | None = None) -> set[str]:
	"""Item codes the customer bought in submitted Sales Orders within the lookback window."""
	if not customer:
		return set()

	if lookback_months is None:
		lookback_months = get_lookback_months()

	params: dict = {"customer": customer}
	date_condition = ""
	if lookback_months and cint(lookback_months) > 0:
		params["cutoff"] = add_months(nowdate(), -cint(lookback_months))
		date_condition = "AND so.transaction_date >= %(cutoff)s"

	rows = frappe.db.sql(
		f"""
		SELECT DISTINCT soi.item_code
		FROM `tabSales Order Item` soi
		INNER JOIN `tabSales Order` so ON so.name = soi.parent
		WHERE so.docstatus = 1
			AND so.customer = %(customer)s
			{date_condition}
		""",
		params,
	)

	return {row[0] for row in rows}


def get_items_requiring_approval(doc) -> list[str]:
	"""Item codes on the Sales Order that are not in the customer's order history.

	Kept for callers that only need the codes. Prefer `mark_items_requiring_approval`
	when the document rows are available so the per-row flag is set too.
	"""
	if not requires_item_approval(doc):
		return []

	history = get_customer_item_history(doc.get("customer"))
	return _collect_required_items(doc, history)


def requires_item_approval(doc) -> bool:
	"""Whether the customer-history gate applies to this document at all."""
	if not has_non_srv_items(doc):
		return False
	if not is_enabled():
		return False

	if cint(doc.get("docstatus")) == 2:
		return False

	customer = doc.get("customer")
	if not customer:
		return False

	if allow_first_order_without_history() and not customer_has_order_history(customer):
		return False

	return True


def _collect_required_items(doc, history: set[str]) -> list[str]:
	required: list[str] = []
	for row in doc.get("items") or []:
		item_code = row.get("item_code")
		if item_code and item_code not in history and item_code not in required:
			required.append(item_code)
	return required


def _set_row_field(row, fieldname, value):
	if hasattr(row, "set"):
		row.set(fieldname, value)
	else:
		row[fieldname] = value


def mark_items_requiring_approval(doc) -> list[str]:
	"""Set the per-row approval flag and return the item codes that need approval.

	The per-row `custom_item_requires_approval` flag is the source of truth; the
	workflow condition and the parent summary are derived from it.
	"""
	if not requires_item_approval(doc):
		for row in doc.get("items") or []:
			_set_row_field(row, ITEM_APPROVAL_FIELD, 0)
		return []

	history = get_customer_item_history(doc.get("customer"))

	required: list[str] = []
	for row in doc.get("items") or []:
		item_code = row.get("item_code")
		needs_approval = bool(item_code) and item_code not in history
		_set_row_field(row, ITEM_APPROVAL_FIELD, 1 if needs_approval else 0)
		if needs_approval and item_code not in required:
			required.append(item_code)

	return required


def doc_has_items_requiring_approval(doc) -> bool:
	"""Aggregate helper used by the workflow condition string."""
	for row in doc.get("items") or []:
		if cint(row.get(ITEM_APPROVAL_FIELD)):
			return True
	return False

def get_active_workflow_state_names() -> set[str]:
	"""Valid workflow states of the currently active Sales Order workflow."""
	name = frappe.db.get_value(
		"Workflow", {"document_type": SALES_ORDER, "is_active": 1}, "name"
	)
	if not name:
		return set()
	return {
		row.state
		for row in frappe.get_doc("Workflow", name).states
	}


def normalize_sales_order_workflow_state(doc, method=None):
	"""Keep `workflow_state` valid for the active workflow.

	A stale client (an open tab from before the workflow was swapped) can send a
	state that is not part of the active workflow, e.g. `"Pending Item Approval"`
	or the old `"Cancle"`. Frappe has no transition from the workflow's first
	state to such a value and the save would fail with
	"Workflow State transition not allowed". Clamp any unknown state to the
	state the active workflow defines for the document's docstatus, before
	Frappe validates the transition.

	Runs on `before_validate` so it executes before `_validate`/`validate_workflow`.
	"""
	state = doc.get(WORKFLOW_STATE_FIELD)
	valid_states = get_active_workflow_state_names()
	if not valid_states:
		return

	if state in valid_states:
		return

	normalized = get_default_workflow_state(doc)

	doc.set(WORKFLOW_STATE_FIELD, normalized)

	# `validate_workflow` compares against the state loaded from the DB. Mirror
	# the correction there too, otherwise it sees a transition between two
	# different states and raises WorkflowTransitionError.
	previous = doc.get_doc_before_save()
	if previous is not None:
		previous.set(WORKFLOW_STATE_FIELD, normalized)


def get_default_workflow_state(doc) -> str:
	"""First workflow state matching the document's current docstatus."""
	docstatus = cstr(doc.get("docstatus") or 0)
	name = frappe.db.get_value(
		"Workflow", {"document_type": SALES_ORDER, "is_active": 1}, "name"
	)
	if not name:
		return STATE_PENDING

	for row in frappe.get_doc("Workflow", name).states:
		if cstr(row.doc_status) == docstatus:
			return row.state

	return STATE_PENDING


def validate_sales_order_item_history(doc, method=None):
	"""Mark the per-row approval flag and refresh the derived parent state.

	Saving is always allowed; submission is gated in
	`validate_sales_order_item_approval_submission`.
	"""
	if doc.is_new():
		doc.set(APPROVED_FIELD, 0)

	required = mark_items_requiring_approval(doc)
	# Derived scalar for the workflow condition; source of truth is the child rows.
	doc.set(APPROVAL_REQUIRED_FIELD, 1 if required else 0)
	doc.set(APPROVAL_SUMMARY_FIELD, build_approval_summary(required))


def validate_sales_order_review_request(doc, method=None):
	previous = doc.get_doc_before_save()
	was_sent_for_review = previous and cint(previous.get(REVIEW_FIELD))
	if not cint(doc.get(REVIEW_FIELD)) or was_sent_for_review:
		return
	if not has_non_srv_items(doc):
		frappe.throw(_("SRV Sales Orders should be submitted directly, not sent for administrator review."))
	if not user_has_sales_order_submitter_role():
		frappe.throw(
			_("Only users with the configured Sales Order role may send orders for review."),
			frappe.PermissionError,
		)


def mark_rejected_order_for_review(doc, method=None):
	"""Treat the explicit rejected-to-pending workflow action as a fresh handoff."""
	previous = doc.get_doc_before_save()
	if (
		previous
		and previous.get(WORKFLOW_STATE_FIELD) == STATE_REJECTED
		and doc.get(WORKFLOW_STATE_FIELD) == STATE_PENDING
		and has_non_srv_items(doc)
	):
		doc.set(REVIEW_FIELD, 1)


def build_approval_summary(required_items: list[str]) -> str:
	"""Display-only HTML pill shown on the parent. Not a stored data field."""
	if not required_items:
		return ""

	items = ", ".join(frappe.bold(item) for item in required_items)
	return frappe.as_unicode(
		f'<div class="indicator-pill orange" style="display:inline-block">'
		f"{_('New items need approval')}: {items}"
		f"</div>"
	)


def validate_sales_order_item_approval_submission(doc, method=None):
	"""Block submission of Sales Orders that still contain unapproved items."""
	required = get_items_requiring_approval(doc)
	if not required:
		return

	if cint(doc.get(APPROVED_FIELD)):
		return

	frappe.throw(
		_(
			"This Sales Order contains item(s) that are not in the customer's order "
			"history: {0}. Send it for approval before submitting."
		).format(", ".join(frappe.bold(item) for item in required)),
		title=_("Item Approval Required"),
	)
