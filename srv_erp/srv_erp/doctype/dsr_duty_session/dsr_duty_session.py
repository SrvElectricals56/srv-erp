import math

import frappe

from srv_erp.smart_dsr.security import SmartDocument


class DSRDutySession(SmartDocument):
	def validate(self):
		super().validate()
		try:
			verified_km = float(self.get("verified_km") or 0)
			if not math.isfinite(verified_km) or verified_km < 0:
				raise ValueError()
		except (TypeError, ValueError):
			frappe.throw("Verified KM must be zero or greater.")
