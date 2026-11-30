import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import escape_html, flt, getdate

from srv_erp.production.permissions import assignment_permission, entry_permission, is_planner
from srv_erp.production.setup import validate_supervisor
from srv_erp.production.service import (
	ASSIGNMENT,
	ENTRY,
	lock_assignment,
	lock_schedule,
	positive_qty,
	prevent_cancel_edits,
	refresh_schedule_progress,
	submitted_qty,
	update_progress,
	validate_production_date,
)


class SRVProductionEntry(Document):
	def _save(self, *args, **kwargs):
		if not self.is_new():
			schedule = frappe.db.get_value(ENTRY, self.name, "schedule")
			if schedule:
				lock_schedule(schedule)
			original = frappe.get_doc(ENTRY, self.name, for_update=True)
			if not entry_permission(original, "write"):
				frappe.throw(_("Not permitted for this production entry."), frappe.PermissionError)
			if self.schedule != original.schedule or self.assignment != original.assignment:
				frappe.throw(_("The source of an existing production entry cannot be changed."))
		return super()._save(*args, **kwargs)

	def validate(self):
		if not self.get("items") and self.assignment:
			self.append(
				"items", {"assignment": self.assignment, "item_code": self.item_code, "qty": self.qty}
			)
		if not self.get("items"):
			frappe.throw(_("Add at least one produced item."))
		if not any(row.assignment for row in self.items):
			self.validate_unplanned_items()
			return
		assignments = self.lock_sources()
		supervisors = {doc.supervisor for doc in assignments.values()}
		if len(supervisors) != 1:
			frappe.throw(_("Create a separate production entry for each supervisor."))
		if len({source.work_area or "Production" for source in assignments.values()}) != 1:
			frappe.throw(_("Create a separate production entry for each work area."))
		first = next(iter(assignments.values()))
		self.company, self.supervisor = first.company, first.supervisor
		self.work_area = first.work_area or "Production"
		for row in self.items:
			if not row.assignment:
				self.validate_unplanned_row(row)
				continue
			source = assignments[row.assignment]
			row.item_code = row.item_code or source.item_code or source.template
			context = _("Entry row {0} ({1}, scheduled {2}, {3})").format(
				row.idx,
				escape_html(row.item_code or source.template),
				source.planned_date,
				escape_html(source.work_area or "Production"),
			)
			item = frappe.get_doc("Item", row.item_code)
			item.check_permission("read")
			if source.item_code and item.name != source.item_code:
				frappe.throw(
					context
					+ ": "
					+ _("Production must use planned variant {0}.").format(escape_html(source.item_code))
				)
			is_template_output = not source.item_code and item.name == source.template
			is_variant_output = not item.has_variants and item.variant_of == source.template
			if item.disabled or not (is_template_output or is_variant_output):
				frappe.throw(
					context
					+ ": "
					+ _("Select planned template {0} or an enabled variant belonging to it.").format(
						escape_html(source.template)
					)
				)

			if item.stock_uom != source.uom:
				frappe.throw(
					context
					+ ": "
					+ _("Produced items must use planned UOM {0}.").format(escape_html(source.uom))
				)
			row.qty = positive_qty(row.qty, context + _(" — Produced Qty"))
			row.item_name = item.item_name
			row.work_area = source.work_area or "Production"
			row.template, row.planned_item = source.template, source.item_code
			row.supervisor, row.uom, row.planned_date = source.supervisor, source.uom, source.planned_date
			row.planned_qty = source.target_qty
			row.previously_produced_qty = submitted_qty(source.name, exclude=self.name)
			row.remaining_qty = flt(max(source.target_qty - row.previously_produced_qty, 0), 6)
		first = next(iter(assignments.values()))
		self.company, self.supervisor = first.company, first.supervisor
		self.work_area = first.work_area or "Production"
		self.schedule_date = min(getdate(row.planned_date) for row in self.items if row.assignment)
		self.item_count = len(self.items)
		self.status = "Draft"
		# Legacy snapshots remain available to integrations, hidden from the form.
		self.assignment, self.template, self.item_code, self.uom = (
			self.items[0].assignment,
			self.items[0].template,
			self.items[0].item_code,
			self.items[0].uom,
		)
		self.qty = self.items[0].qty
		validate_production_date(self.production_date)

	def validate_unplanned_row(self, row):
		item = frappe.get_doc("Item", row.item_code)
		item.check_permission("read")
		if item.disabled:
			frappe.throw(_("Row {0}: select an enabled item.").format(row.idx))
		row.qty = positive_qty(row.qty, _("Row {0} — Produced Qty").format(row.idx))
		row.item_name, row.uom = item.item_name, item.stock_uom
		row.template = row.planned_item = row.planned_date = None
		row.supervisor = self.supervisor
		row.work_area = self.work_area
		row.planned_qty = row.previously_produced_qty = row.remaining_qty = 0

	def validate_unplanned_items(self):
		validate_supervisor(self.supervisor)
		for row in self.items:
			self.validate_unplanned_row(row)
		self.assignment = self.template = self.schedule_date = None
		self.item_code, self.uom, self.qty = self.items[0].item_code, self.items[0].uom, self.items[0].qty
		self.item_count, self.status = len(self.items), "Draft"
		validate_production_date(self.production_date)

	def lock_sources(self):
		names = sorted({row.assignment for row in self.items if row.assignment})
		if not names:
			return {}
		schedule = frappe.db.get_value(ASSIGNMENT, names[0], "schedule")
		if not schedule or (self.schedule and self.schedule != schedule):
			frappe.throw(_("The production entry source schedule does not match its items."))
		self.schedule = schedule
		if lock_schedule(schedule) != 1:
			frappe.throw(_("Production can only be recorded against a submitted schedule."))
		sources = {}
		for name in names:
			# Check parent identity before locking another schedule: one lock order.
			if frappe.db.get_value(ASSIGNMENT, name, "schedule") != schedule:
				frappe.throw(_("All production entry rows must belong to the same schedule."))
			doc, _status = lock_assignment(name)
			if not assignment_permission(doc, "read"):
				frappe.throw(_("Not permitted for one or more planned items."), frappe.PermissionError)
			if doc.status == "Cancelled":
				frappe.throw(_("Cancelled production assignments cannot be fulfilled."))
			sources[name] = doc
		return sources

	def before_submit(self):
		self.lock_sources()
		self.status = "Submitted"

	def on_submit(self):
		self.update_source_progress()

	def before_cancel(self):
		prevent_cancel_edits(self)
		if not is_planner() or not entry_permission(self, "cancel"):
			frappe.throw(
				_("Only a production planner can cancel production entries."), frappe.PermissionError
			)
		self.lock_sources()
		self.status = "Cancelled"

	def on_cancel(self):
		self.update_source_progress()

	def update_source_progress(self):
		for name in sorted({row.assignment for row in self.items if row.assignment}):
			update_progress(lock_assignment(name)[0], refresh_schedule=False)
		if self.schedule and any(row.assignment for row in self.items):
			refresh_schedule_progress(self.schedule)
