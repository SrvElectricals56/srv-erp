"""Apply approved-order access changes without locking a profile in a queue."""

from frappe.core.doctype.role_profile.role_profile import RoleProfile

from srv_erp.selling.sales_order_admin import EDIT_APPROVED_ORDER_ROLE


class ApprovedOrderRoleProfile(RoleProfile):
	def on_update(self):
		previous = self.get_doc_before_save()
		profiles = [self, previous] if previous else [self]
		if any(row.role == EDIT_APPROVED_ORDER_ROLE for profile in profiles for row in profile.roles):
			self.clear_cache()
			self.update_all_users()
		else:
			super().on_update()
