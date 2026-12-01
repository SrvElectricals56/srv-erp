import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


def validate_brand_schedule_day(day_of_month) -> None:
	day = cint(day_of_month)
	if not (1 <= day <= 31):
		frappe.throw(_("Day of Month must be between 1 and 31."))


def validate_brand_schedule_dates(doc, method=None) -> None:
	"""Validate recurring day_of_month entries on Brand before save."""
	for row in doc.get("brand_schedule_date") or []:
		validate_brand_schedule_day(row.get("day_of_month"))


class BrandScheduleDate(Document):
	def validate(self):
		validate_brand_schedule_day(self.day_of_month)
