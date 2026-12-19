"""Keep the Sales Home customer list scoped to its mapped salesperson."""

import frappe

from srv_erp.smart_dsr.home import enabled
from srv_erp.selling.sales_person_user_mapping import get_mapped_sales_person


def query(user=None):
	user = user or frappe.session.user
	if not enabled(user):
		return ""
	sales = get_mapped_sales_person(user)
	if not sales:
		return "1=0"
	return "`tabCustomer`.`sales_person` = {}".format(frappe.db.escape(sales))


def permission(doc, user=None, permission_type=None, **kwargs):
	user = user or frappe.session.user
	if not enabled(user) or doc.is_new() or permission_type == "create":
		return None
	sales = get_mapped_sales_person(user)
	if not sales or doc.get("sales_person") != sales:
		return False
	return None


def assign_new_customer(doc, method=None):
	if not doc.is_new() or not enabled():
		return
	sales = get_mapped_sales_person()
	if not sales:
		frappe.throw("Ask Administrator to map your User to an enabled Sales Person before adding a customer.")
	# Apply on the server for full forms, Quick Entry and API creation alike.
	doc.sales_person = sales
