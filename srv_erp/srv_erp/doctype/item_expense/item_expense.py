import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ItemExpense(Document):
	def validate(self):
		self.total_cost = flt(
			sum(flt(row.exp_amount, 9) for row in self.get("expense") or []),
			6,
		)

		if not self.item_code:
			return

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
