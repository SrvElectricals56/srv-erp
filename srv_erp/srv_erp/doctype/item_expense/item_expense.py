import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ItemExpense(Document):
	def validate(self):
		for index, row in enumerate(self.get("expense") or [], start=1):
			exp_name = (row.exp_name or "").strip()
			if not exp_name:
				frappe.throw(
					_("Row {0}: Exp. Name is mandatory.").format(row.idx or index)
				)

		self.total_cost = flt(
			sum(flt(row.exp_amount, 9) for row in self.get("expense") or []),
			6,
		)

		if not self.item_code:
			return

		variant_of = frappe.get_cached_value("Item", self.item_code, "variant_of")
		if variant_of:
			frappe.throw(
				_("Item Expense must be recorded for template {0}, not variant {1}.").format(
					variant_of, self.item_code
				)
			)

		existing = frappe.db.exists(
			"Item Expense",
			{"item_code": self.item_code, "name": ["!=", self.name or ""]},
		)
		if existing:
			frappe.throw(
				_("An Item Expense already exists for item {0}. Update that record instead.").format(
					self.item_code
				)
			)
