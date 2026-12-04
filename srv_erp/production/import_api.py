import json
from pathlib import Path

import frappe
from frappe import _

from script.dispatch_schedule_json_provider import (
	NoSchedulableItemsError,
	generate_schedule_payloads,
)
from srv_erp.production.service import SCHEDULE, require_planner


def _log_skipped_items(skipped_items: list[dict]) -> None:
	frappe.logger("production_schedule_import").warning(
		"Skipped unresolved or ambiguous production schedule rows: %s",
		json.dumps(skipped_items, ensure_ascii=False),
	)


@frappe.whitelist(methods=["POST"])
def create_module_box_draw_schedule(
	file_url,
	year,
	company="SRV Electricals",
	supervisor="amanbess000@gmail.com",
	supervisor_name="Aman",
	work_area="Fabrication",
	month="DEC",
):
	"""Create draft production schedules from an uploaded Excel File."""
	require_planner(company)
	
	try:
		schedule_year = int(year)

	except (TypeError, ValueError):
		frappe.throw(_("Schedule year must be a four-digit year."))

	if not 1000 <= schedule_year <= 9999:
		frappe.throw(_("Schedule year must be a four-digit year."))

	if not isinstance(file_url, str) or not file_url.strip():
		frappe.throw(_("Select an uploaded Excel file."))

	file_name = frappe.db.exists("File", {"file_url": file_url})

	if not file_name:
		frappe.throw(_("Select an uploaded Excel file."))
	file_doc = frappe.get_doc("File", file_name)
	file_doc.check_permission("read")
	if not (file_doc.file_name or "").lower().endswith(".xlsx"):
		frappe.throw(_("The uploaded schedule must be an .xlsx workbook."))

	workbook_path = Path(file_doc.get_full_path())
	if not workbook_path.is_file():
		frappe.throw(_("The uploaded schedule file could not be found on this site."))

	skipped_items = []
	try:
		payloads, skipped_items = generate_schedule_payloads(
			str(workbook_path),
			schedule_year,
			company=company,
			supervisor=supervisor,
			supervisor_name=supervisor_name,
			work_area=work_area,
			brand_map={"HL": "Home light"},
			month_override=month,
		)
	except NoSchedulableItemsError as exc:
		_log_skipped_items(exc.skipped_items)
		frappe.throw(_("{0} Skipped rows: {1}").format(str(exc), json.dumps(exc.skipped_items)))
	except ValueError as exc:
		frappe.throw(_("Could not import the schedule workbook: {0}").format(str(exc)))

	if skipped_items:
		_log_skipped_items(skipped_items)
	titles = set()
	for payload in payloads:
		if payload["title"] in titles:
			frappe.throw(_("The workbook produced duplicate schedule titles: {0}.").format(payload["title"]))
		titles.add(payload["title"])
		existing = frappe.db.get_value(
			SCHEDULE, {"company": company, "title": payload["title"]}, "name"
		)
		if existing:
			frappe.throw(
				_("A production schedule with this title already exists: {0}.").format(existing)
			)

	schedules = []
	for payload in payloads:
		schedule = frappe.get_doc(payload)
		schedule.insert()
		schedules.append(
			{
				"name": schedule.name,
				"title": schedule.title,
				"status": schedule.status,
				"item_count": len(schedule.items),
				"occurrence_count": schedule.occurrence_count,
			}
		)
	first_schedule = schedules[0]
	return {
		"name": first_schedule["name"],
		"title": first_schedule["title"],
		"status": first_schedule["status"],
		"item_count": sum(schedule["item_count"] for schedule in schedules),
		"occurrence_count": sum(schedule["occurrence_count"] for schedule in schedules),
		"schedule_count": len(schedules),
		"schedules": schedules,
		"skipped_count": len(skipped_items),
		"skipped_items": skipped_items,
	}
