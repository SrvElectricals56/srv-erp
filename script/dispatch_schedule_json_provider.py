"""Generate an SRV Production Schedule JSON from a module-box draw workbook.

Run from the bench root with its Python interpreter. ``--template-map`` must
map every dimension in the sheet to the corresponding Item template code.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from calendar import month_abbr, month_name, monthrange
from datetime import date
from pathlib import Path

import frappe
from openpyxl import load_workbook


MONTHS = {
	"JAN": 1,
	"JANUARY": 1,
	"FEB": 2,
	"FEBRUARY": 2,
	"MAR": 3,
	"MARCH": 3,
	"APR": 4,
	"APRIL": 4,
	"MAY": 5,
	"JUN": 6,
	"JUNE": 6,
	"JUL": 7,
	"JULY": 7,
	"AUG": 8,
	"AUGUST": 8,
	"SEP": 9,
	"SEPT": 9,
	"SEPTEMBER": 9,
	"OCT": 10,
	"OCTOBER": 10,
	"NOV": 11,
	"NOVEMBER": 11,
	"DEC": 12,
	"DECEMBER": 12,
}
SCHEDULE_DOCTYPE = "SRV Production Schedule"
SCHEDULE_ITEM_DOCTYPE = "SRV Production Schedule Item"
RESPONSIBILITY_DOCTYPE = "SRV Production Schedule Responsibility"
PLANE_BRAND = "plane"


class NoSchedulableItemsError(ValueError):
	def __init__(self, skipped_items: list[dict]):
		self.skipped_items = skipped_items
		super().__init__(
			f"No schedule was created because all {len(skipped_items)} rows were unresolved or ambiguous."
		)


def _normalize(value: object) -> str:
	return " ".join(str(value or "").replace("×", "x").split()).casefold()


def _day_number(value: object) -> int | None:
	if isinstance(value, bool) or not isinstance(value, (int, float)):
		return None
	if not float(value).is_integer():
		return None
	return int(value)


def _find_day_header(worksheet):
	candidates = []
	for row_number, row_values in enumerate(
		worksheet.iter_rows(min_row=1, max_row=12, values_only=True), start=1
	):
		for start_column, value in enumerate(row_values):
			if _day_number(value) != 1:
				continue
			days = []
			for column, cell_value in enumerate(row_values[start_column:], start=start_column):
				day = _day_number(cell_value)
				if day != len(days) + 1:
					break
				days.append((column, day))
				if day == 31:
					break
			if len(days) < 28:
				continue

			month = None
			for cell_value in reversed(row_values[:start_column]):
				token = str(cell_value or "").strip().upper().rstrip(".")
				if token in MONTHS:
					month = MONTHS[token]
					break
			if month:
				candidates.append((len(days), row_number, month, days))

	if not candidates:
		raise ValueError("Could not find a row with a month label and day columns 1 through 28.")

	candidates.sort(reverse=True)
	_, row_number, month, days = candidates[0]
	return row_number, month, days


def _parse_quantity(value: object, row_number: int, day: int) -> int | float | None:
	if value is None or value == "":
		return None
	if isinstance(value, bool):
		raise ValueError(f"Row {row_number}, day {day}: boolean values are not quantities.")
	try:
		quantity = float(value)
	except (TypeError, ValueError) as exc:
		raise ValueError(f"Row {row_number}, day {day}: invalid quantity {value!r}.") from exc
	if not math.isfinite(quantity) or quantity < 0:
		raise ValueError(f"Row {row_number}, day {day}: quantity must be a finite non-negative number.")
	if quantity.is_integer():
		return int(quantity)
	return quantity


def _month_number(value: int | str) -> int:
	if isinstance(value, int) and not isinstance(value, bool) and value in range(1, 13):
		return value
	month = MONTHS.get(str(value).strip().upper())
	if not month:
		raise ValueError(f"Unknown schedule month: {value!r}.")
	return month


def parse_module_box_sheet(
	worksheet, year: int, month_override: int | str | None = None
) -> tuple[int, list[dict]]:
	"""Read non-zero size/brand/day cells from the workbook's draw matrix."""
	try:
		date(year, 1, 1)
	except (TypeError, ValueError, OverflowError) as exc:
		raise ValueError(f"Invalid schedule year: {year!r}.") from exc

	header_row, month, day_columns = _find_day_header(worksheet)
	if month_override is not None:
		month = _month_number(month_override)
	last_day = monthrange(year, month)[1]
	current_size = None
	entries = []
	for row_number, row in enumerate(
		worksheet.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1
	):
		if any(str(value or "").strip().upper() == "TOTAL" for value in row[:3]):
			break

		size_match = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", str(row[1] or ""))
		if size_match:
			current_size = f"{size_match.group(1)}x{size_match.group(2)}"
		brand = str(row[2] or "").strip() if len(row) > 2 else ""
		if not current_size or not brand:
			continue

		for column, day in day_columns:
			value = row[column] if column < len(row) else None
			quantity = _parse_quantity(value, row_number, day)
			if quantity is None or quantity == 0:
				continue
			if day > last_day:
				raise ValueError(
					f"Row {row_number}, day {day}: {MONTHS_BY_NUMBER[month]} has only {last_day} days."
				)
			entries.append(
				{
					"size": current_size,
					"brand": brand,
					"date": date(year, month, day).isoformat(),
					"qty": quantity,
				}
			)

	if not entries:
		raise ValueError("No positive daily quantities were found in the draw schedule.")
	return month, entries


MONTHS_BY_NUMBER = {number: month_name[number] for number in range(1, 13)}
MONTH_ABBREVIATIONS = {number: month_abbr[number] for number in range(1, 13)}


def _load_templates(template_map: dict[str, str], sizes: set[str]) -> dict[str, dict]:
	if not sizes:
		return {}
	normalized_map = {_normalize(size): code for size, code in (template_map or {}).items()}
	missing = sorted(size for size in sizes if _normalize(size) not in normalized_map)
	if missing:
		raise ValueError(
			"Add template item codes for these workbook sizes in template_map: " + ", ".join(missing)
		)

	codes = sorted({normalized_map[_normalize(size)] for size in sizes})
	records = frappe.get_all(
		"Item",
		filters={"name": ["in", codes]},
		fields=["name", "item_name", "stock_uom", "disabled", "has_variants"],
	)
	by_code = {row.name: row for row in records}
	resolved = {}
	for size in sizes:
		code = normalized_map[_normalize(size)]
		item = by_code.get(code)
		if not item:
			raise ValueError(f"Template item {code!r} for size {size} does not exist.")
		if item.disabled or not item.has_variants:
			raise ValueError(f"Template item {code!r} for size {size} must be enabled and have variants.")
		resolved[size] = item
	return resolved


def _discover_template_map(sizes: set[str], item_group: str) -> dict[str, str]:
	if not sizes:
		return {}
	items = frappe.get_all(
		"Item",
		filters={"item_group": item_group, "has_variants": 1, "disabled": 0},
		fields=["name", "item_name"],
	)
	candidates = {size: [] for size in sizes}
	for item in items:
		match = re.search(r"(?<!\d)(\d+)\s*[xX×]\s*(\d+)(?!\d)", item.item_name or "")
		if not match:
			continue
		size = f"{match.group(1)}x{match.group(2)}"
		if size in candidates:
			candidates[size].append(item.name)

	resolved = {}
	for size, matches in candidates.items():
		if len(matches) != 1:
			detail = ", ".join(matches) or "none"
			raise ValueError(
				f"Expected one enabled variant template for size {size} in Item Group "
				f"{item_group!r}; found {detail}."
			)
		resolved[size] = matches[0]
	return resolved


def _load_brand_values(attribute: str) -> dict[str, str]:
	rows = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": attribute},
		fields=["attribute_value", "abbr"],
	)
	aliases = {}
	for row in rows:
		for alias in (row.attribute_value, row.abbr):
			key = _normalize(alias)
			if not key:
				continue
			previous = aliases.get(key)
			if previous and previous != row.attribute_value:
				raise ValueError(f"Brand alias {alias!r} is ambiguous in Item Attribute {attribute!r}.")
			aliases[key] = row.attribute_value
	return aliases


def _load_variants(
	templates: dict[str, dict], attribute: str
) -> tuple[dict[tuple[str, str], dict], dict[tuple[str, str], str]]:
	template_codes = sorted({item.name for item in templates.values()})
	variants = frappe.get_all(
		"Item",
		filters={
			"variant_of": ["in", template_codes],
			"disabled": 0,
			"has_variants": 0,
		},
		fields=["name", "variant_of", "item_name", "stock_uom"],
	)
	if not variants:
		return {}, {}

	attributes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ["in", [item.name for item in variants]], "attribute": attribute},
		fields=["parent", "attribute_value"],
	)
	variant_by_name = {item.name: item for item in variants}
	candidates = {}
	brand_values = {}
	for row in attributes:
		variant = variant_by_name[row.parent]
		key = (variant.variant_of, _normalize(row.attribute_value))
		candidates.setdefault(key, []).append(variant)
		brand_values[key] = row.attribute_value

	found = {}
	conflicts = {}
	for key, matching_variants in candidates.items():
		if len(matching_variants) == 1:
			found[key] = matching_variants[0]
			continue

		template, _ = key
		expected_item_code = _normalize(f"{template}-{brand_values[key]}")
		exact_matches = [
			variant for variant in matching_variants if _normalize(variant.name) == expected_item_code
		]
		if len(exact_matches) == 1:
			found[key] = exact_matches[0]
			continue

		brand_value = brand_values[key]
		if len(exact_matches) > 1:
			conflicts[key] = (
				f"More than one enabled variant of {template!r} matches the canonical item code "
				f"for {attribute}={brand_value!r}: "
				+ ", ".join(sorted(variant.name for variant in exact_matches))
			)
		else:
			conflicts[key] = (
				f"More than one enabled variant of {template!r} has {attribute}={brand_value!r}, "
				"and none has the canonical item code: "
				+ ", ".join(sorted(variant.name for variant in matching_variants))
			)
	return found, conflicts


def _user_title(supervisor: str) -> str:
	first_name = frappe.db.get_value("User", supervisor, "first_name")
	if first_name:
		return first_name.strip()
	return supervisor.split("@", 1)[0].split(".", 1)[0].title()


def generate_schedule_payload(
	workbook_path: str,
	year: int,
	template_map: dict[str, str] | None = None,
	company: str = "SRV Electricals",
	supervisor: str = "amanbess000@gmail.com",
	work_area: str = "Fabrication",
	brand_attribute: str = "Brand",
	brand_map: dict[str, str] | None = None,
	gp_template_map: dict[str, str] | None = None,
	month_override: int | str | None = None,
	supervisor_label: str | None = None,
	skipped_items: list[dict] | None = None,
) -> dict:
	"""Build the unsaved SRV Production Schedule form payload for a draw workbook."""
	path = Path(workbook_path)
	if not path.is_file():
		raise FileNotFoundError(f"Workbook not found: {path}")

	workbook = load_workbook(path, data_only=True, read_only=True)
	try:
		recognized = []
		for worksheet in workbook.worksheets:
			try:
				recognized.append(
					(worksheet, *parse_module_box_sheet(worksheet, year, month_override))
				)
			except ValueError as exc:
				if "Could not find a row with a month label" not in str(exc):
					raise
		if len(recognized) != 1:
			raise ValueError(
				f"Expected exactly one module-box draw sheet; found {len(recognized)} recognized sheets."
			)
		worksheet, month, entries = recognized[0]
	finally:
		workbook.close()

	if not frappe.db.exists("Company", company):
		raise ValueError(f"Company {company!r} does not exist.")
	if not frappe.db.exists("User", supervisor):
		raise ValueError(f"Supervisor user {supervisor!r} does not exist.")
	if not frappe.db.exists("Operation", work_area):
		raise ValueError(f"Work area / Operation {work_area!r} does not exist.")

	pc_sizes = {
		entry["size"] for entry in entries if _normalize(entry["brand"]) != "mrr gp"
	}
	gp_sizes = {
		entry["size"] for entry in entries if _normalize(entry["brand"]) == "mrr gp"
	}
	pc_template_map = template_map or _discover_template_map(pc_sizes, "Module Box Draw PC")
	if gp_sizes:
		gp_template_map = gp_template_map or _discover_template_map(gp_sizes, "Module Box Draw GP")
	templates = {
		("pc", size): item for size, item in _load_templates(pc_template_map, pc_sizes).items()
	}
	if gp_sizes:
		templates.update(
			{
				("gp", size): item
				for size, item in _load_templates(gp_template_map, gp_sizes).items()
			}
		)
	brand_values = _load_brand_values(brand_attribute)
	variants, variant_conflicts = _load_variants(
		{f"{group}:{size}": item for (group, size), item in templates.items()}, brand_attribute
	)
	brand_overrides = {_normalize(code): value for code, value in (brand_map or {}).items()}

	item_rows = []
	skipped_rows = []
	for entry in entries:
		is_gp = _normalize(entry["brand"]) == "mrr gp"
		template = templates[("gp" if is_gp else "pc", entry["size"])]
		brand = entry["brand"]
		variant_brand = "MRR" if is_gp else brand
		item_code = ""
		item_name = template.item_name
		if _normalize(brand) != PLANE_BRAND:
			brand_value = brand_overrides.get(_normalize(variant_brand))
			if brand_value is None:
				brand_value = brand_values.get(_normalize(variant_brand))
			if not brand_value:
				raise ValueError(
					f"Brand {brand!r} is not an abbreviation or value of Item Attribute "
					f"{brand_attribute!r}; add it to brand_map."
				)
			variant_key = (template.name, _normalize(brand_value))
			if variant_key in variant_conflicts:
				skipped_rows.append(
					{
						"size": entry["size"],
						"brand": brand,
						"date": entry["date"],
						"qty": entry["qty"],
						"template": template.name,
						"reason": variant_conflicts[variant_key],
					}
				)
				continue
			variant = variants.get(variant_key)
			if not variant:
				raise ValueError(
					f"No enabled variant for template {template.name!r} has "
					f"{brand_attribute}={brand_value!r} (workbook brand {brand!r})."
				)
			if variant.stock_uom != template.stock_uom:
				raise ValueError(
					f"Variant {variant.name!r} UOM {variant.stock_uom!r} differs from "
					f"template UOM {template.stock_uom!r}."
				)
			item_code = variant.name
			item_name = variant.item_name

		entry_date = entry["date"]
		qty = entry["qty"]
		item_rows.append(
			{
				"doctype": SCHEDULE_ITEM_DOCTYPE,
				"template": template.name,
				"item_code": item_code,
				"item_name": item_name,
				"uom": template.stock_uom,
				"from_date": entry_date,
				"to_date": entry_date,
				"frequency": "Once",
				"qty_per_occurrence": qty,
				"occurrence_count": 1,
				"planned_qty": qty,
				"completed_qty": 0,
				"remaining_qty": qty,
				"percent_completed": 0,
				"schedule_date": entry_date,
			}
		)

	if skipped_items is not None:
		skipped_items.extend(skipped_rows)
	if not item_rows:
		raise NoSchedulableItemsError(skipped_rows)

	dates = sorted({row["from_date"] for row in item_rows})
	first_item = item_rows[0]
	return {
		"doctype": SCHEDULE_DOCTYPE,
		"title": (
			f"{MONTH_ABBREVIATIONS[month]} - Draw Module Box - "
			f"{supervisor_label or _user_title(supervisor)}"
		),
		"company": company,
		"status": "Draft",
		"percent_completed": 0,
		"total_items": len(item_rows),
		"remaining_items": len(item_rows),
		"occurrence_count": len(dates),
		"start_date": dates[0],
		"end_date": dates[-1],
		"frequency": "Once",
		"interval": 1,
		"recurrence_unit": "Days",
		"template": first_item["template"],
		"supervisor": supervisor,
		"uom": first_item["uom"],
		"qty_per_occurrence": first_item["qty_per_occurrence"],
		"schedule_date": dates[0],
		"items": item_rows,
		"responsibilities": [
			{
				"doctype": RESPONSIBILITY_DOCTYPE,
				"supervisor": supervisor,
				"work_area": work_area,
				"status": "Planned",
				"percent_completed": 0,
			}
		],
	}


ITEM_GROUPS = (
	'Fan Box 2.5" & 3" Range',
	'Fan Box 4" Range',
	'Fan Box 4.5" Range',
	"Conc. Box Draw",
	"Conc. Box Round Plane",
	"Conc. Box Round Ring",
	"Conc. Box Nipple",
	"Conc. Box 8 Pehlu Ring",
)


def _date_groups(row_values: tuple) -> list[list[tuple[int, int]]]:
	groups = []
	for month_column, value in enumerate(row_values):
		if str(value or "").strip().upper().rstrip(".") not in MONTHS:
			continue
		days = []
		for column in range(month_column + 1, len(row_values)):
			day = _day_number(row_values[column])
			if day is None or (days and day != days[-1][1] + 1):
				break
			days.append((column, day))
			if day == 31:
				break
		if days and (
			(days[0][1] == 1 and len(days) >= 28)
			or (days[0][1] >= 25 and len(days) >= 7)
		):
			groups.append(days)
	return groups


def _fabrication_section_label(worksheet, header_row: int, previous_header: int = 0) -> str:
	start = max(previous_header + 1, header_row - 8, 1)
	for row_number in range(header_row, start - 1, -1):
		values = next(
			worksheet.iter_rows(min_row=row_number, max_row=row_number, values_only=True)
		)
		text = " ".join(
			str(value).strip()
			for value in values[:5]
			if isinstance(value, str) and value.strip()
		)
		if "fabrication" in text.casefold():
			return text
		if "sharing" in text.casefold() or "sheet cutting" in text.casefold():
			return text
	title = worksheet.title
	return title if "fabrication" in title.casefold() else ""


def _section_person(label: str) -> str:
	prefix = re.split(r"fabrications?", label, maxsplit=1, flags=re.IGNORECASE)[0]
	prefix = re.sub(r"\b(?:fan\s*box|fanbox|concealed|box|draw|joint)\b", "", prefix, flags=re.I)
	person = re.sub(r"[^A-Za-z0-9 ]+", " ", prefix).strip()
	person = " ".join(person.split())
	if len(person) <= 4 and person.isupper():
		return person
	return person.title()


def _schedule_category(workbook_path: str, labels: list[str]) -> str:
	source = f"{Path(workbook_path).stem} {' '.join(labels)}".casefold()
	is_fan = "fan" in source
	is_concealed = "conc" in source or "concealed" in source
	is_joint = "joint" in source
	is_draw = "draw" in source
	if is_fan and is_joint:
		return "Fan Box Joint"
	if is_fan and is_draw:
		return "Fan Box Draw"
	if is_concealed and is_joint:
		return "Concealed Box Joint"
	if is_concealed and is_draw:
		return "Concealed Box Draw"
	raise ValueError("Could not identify whether the workbook is Fan Box or Concealed Box Draw/Joint.")


def _parse_fabrication_workbook(
	workbook_path: str, year: int, month_override: int | str | None
) -> tuple[int, list[dict]]:
	month = _month_number(month_override or "DEC")
	last_day = monthrange(year, month)[1]
	try:
		date(year, month, 1)
	except (TypeError, ValueError, OverflowError) as exc:
		raise ValueError(f"Invalid schedule year: {year!r}.") from exc

	workbook = load_workbook(workbook_path, data_only=True, read_only=True)
	sections: dict[tuple[str, str], dict] = {}
	try:
		for worksheet in workbook.worksheets:
			rows = list(worksheet.iter_rows(values_only=True))
			header_rows = []
			for row_number, values in enumerate(rows, start=1):
				groups = _date_groups(values)
				if groups and groups[0][0][1] == 1 and len(groups[0]) >= 28:
					header_rows.append((row_number, groups))

			previous_header = 0
			for header_index, (header_row, groups) in enumerate(header_rows):
				label = _fabrication_section_label(worksheet, header_row, previous_header)
				previous_header = header_row
				if not label or "fabrication" not in label.casefold():
					continue
				if "sharing" in label.casefold() or "sheet cutting" in label.casefold():
					continue
				category = _schedule_category(workbook_path, [label])
				person = _section_person(label)
				section_key = (category, person.casefold() if person else "")
				section = sections.setdefault(
					section_key, {"category": category, "person": person, "rows": []}
				)
				data_start = groups[0][0][0]
				product_column = data_start - 2
				brand_column = data_start - 1
				if product_column < 0:
					continue

				stop_row = (
					header_rows[header_index + 1][0]
					if header_index + 1 < len(header_rows)
					else len(rows) + 1
				)
				current_product = ""
				quantities: dict[tuple[str, str, str], int | float] = {}
				for row_number in range(header_row + 1, stop_row):
					row = rows[row_number - 1]
					if any(str(value or "").strip().upper() == "TOTAL" for value in row[:data_start]):
						break
					product_value = row[product_column] if product_column < len(row) else None
					brand_value = row[brand_column] if brand_column < len(row) else None
					if product_value is not None and str(product_value).strip():
						current_product = str(product_value).strip()
					brand = str(brand_value or "").strip()
					if not current_product or not brand:
						continue
					for date_group in groups:
						for column, day in date_group:
							value = row[column] if column < len(row) else None
							quantity = _parse_quantity(value, row_number, day)
							if quantity is None or quantity == 0:
								continue
							if day > last_day:
								raise ValueError(
									f"Row {row_number}, day {day}: {MONTHS_BY_NUMBER[month]} has only "
									f"{last_day} days."
								)
							entry_date = date(year, month, day).isoformat()
							key = (current_product, brand, entry_date)
							quantities[key] = quantities.get(key, 0) + quantity
				section["rows"].extend(
					{
						"product": product,
						"brand": brand,
						"date": entry_date,
						"qty": quantity,
					}
					for (product, brand, entry_date), quantity in quantities.items()
				)
	finally:
		workbook.close()

	if not sections:
		raise ValueError("No Fabrication daily schedule sections were found in the workbook.")
	return month, list(sections.values())


def _product_tokens(value: str) -> set[str]:
	tokens = set(re.findall(r"[a-z]+|\d+(?:\.\d+)?(?:/\d+)?", value.casefold()))
	return tokens - {"pc", "nos", "nano"}


def _brand_for_row(brand: str) -> tuple[str, str | None]:
	parts = brand.strip().split()
	subtype = None
	if len(parts) > 1 and parts[-1].casefold() in {"rg", "pl"}:
		subtype = parts.pop().casefold()
	return " ".join(parts), subtype


def _generic_schedule_payloads(
	workbook_path: str,
	year: int,
	company: str,
	supervisor: str,
	supervisor_name: str,
	work_area: str,
	brand_attribute: str,
	brand_map: dict[str, str] | None,
	month_override: int | str | None,
	skipped_items: list[dict],
) -> list[dict]:
	month, sections = _parse_fabrication_workbook(workbook_path, year, month_override)
	if not frappe.db.exists("Company", company):
		raise ValueError(f"Company {company!r} does not exist.")
	if not frappe.db.exists("User", supervisor):
		raise ValueError(f"Supervisor user {supervisor!r} does not exist.")
	if not frappe.db.exists("Operation", work_area):
		raise ValueError(f"Work area / Operation {work_area!r} does not exist.")

	template_rows = frappe.get_all(
		"Item",
		filters={"item_group": ["in", ITEM_GROUPS], "has_variants": 1, "disabled": 0},
		fields=["name", "item_name", "item_group", "stock_uom", "disabled", "has_variants"],
	)
	template_by_name = {item.name: item for item in template_rows}
	variant_templates = {f"generic:{name}": item for name, item in template_by_name.items()}
	variants, conflicts = _load_variants(variant_templates, brand_attribute)
	brand_values = _load_brand_values(brand_attribute)
	brand_overrides = {
		_normalize(key): value for key, value in (brand_map or {}).items()
	}

	payloads = []
	for section in sections:
		resolved_rows = {}
		for entry in section["rows"]:
			workbook_brand, subtype = _brand_for_row(entry["brand"])
			product_tokens = _product_tokens(entry["product"])
			template_candidates = [
				template
				for template in template_rows
				if product_tokens and product_tokens <= _product_tokens(template.item_name or "")
			]
			if subtype:
				template_candidates = [
					template
					for template in template_candidates
					if subtype in _product_tokens(template.item_name or "")
				]
			if not template_candidates:
				skipped_items.append(
					{**entry, "reason": "No enabled variant template matches this product description."}
				)
				continue

			is_plane = _normalize(workbook_brand) == PLANE_BRAND
			brand_value = None
			if not is_plane:
				brand_value = brand_overrides.get(_normalize(workbook_brand))
				if brand_value is None:
					brand_value = brand_values.get(_normalize(workbook_brand))
				if not brand_value:
					skipped_items.append(
						{**entry, "reason": f"Brand {workbook_brand!r} is not a Brand attribute value."}
					)
					continue

			if len(template_candidates) > 1 and brand_value:
				matching = [
					template
					for template in template_candidates
					if (template.name, _normalize(brand_value)) in variants
					or (template.name, _normalize(brand_value)) in conflicts
				]
				if matching:
					template_candidates = matching
			if len(template_candidates) != 1:
				skipped_items.append(
					{
						**entry,
						"reason": "Product description matches multiple templates: "
						+ ", ".join(sorted(template.name for template in template_candidates)),
					}
				)
				continue

			template = template_candidates[0]
			item_code = ""
			item_name = template.item_name
			if brand_value:
				variant_key = (template.name, _normalize(brand_value))
				if variant_key in conflicts:
					skipped_items.append(
						{**entry, "template": template.name, "reason": conflicts[variant_key]}
					)
					continue
				variant = variants.get(variant_key)
				if not variant:
					skipped_items.append(
						{
							**entry,
							"template": template.name,
							"reason": f"No enabled {brand_attribute}={brand_value!r} variant exists.",
						}
					)
					continue
				if variant.stock_uom != template.stock_uom:
					skipped_items.append(
						{
							**entry,
							"template": template.name,
							"reason": f"Variant UOM {variant.stock_uom!r} differs from template UOM "
							f"{template.stock_uom!r}.",
						}
					)
					continue
				item_code = variant.name
				item_name = variant.item_name

			resolved_key = (template.name, item_code, entry["date"])
			if resolved_key not in resolved_rows:
				resolved_rows[resolved_key] = {
					"doctype": SCHEDULE_ITEM_DOCTYPE,
					"template": template.name,
					"item_code": item_code,
					"item_name": item_name,
					"uom": template.stock_uom,
					"from_date": entry["date"],
					"to_date": entry["date"],
					"frequency": "Once",
					"qty_per_occurrence": 0,
					"occurrence_count": 1,
					"planned_qty": 0,
					"completed_qty": 0,
					"remaining_qty": 0,
					"percent_completed": 0,
					"schedule_date": entry["date"],
				}
			row = resolved_rows[resolved_key]
			row["qty_per_occurrence"] += entry["qty"]
			row["planned_qty"] += entry["qty"]
			row["remaining_qty"] += entry["qty"]

		item_rows = sorted(
			resolved_rows.values(),
			key=lambda row: (row["from_date"], row["template"], row["item_code"]),
		)
		if not item_rows:
			continue
		dates = sorted({row["from_date"] for row in item_rows})
		category = section["category"]
		title_person = supervisor_name
		if section["person"]:
			title_person = f"{title_person} ({section['person']})"
		first_item = item_rows[0]
		payloads.append(
			{
				"doctype": SCHEDULE_DOCTYPE,
				"title": f"{MONTH_ABBREVIATIONS[month]} - {category} - {title_person}",
				"company": company,
				"status": "Draft",
				"percent_completed": 0,
				"total_items": len(item_rows),
				"remaining_items": len(item_rows),
				"occurrence_count": len(dates),
				"start_date": dates[0],
				"end_date": dates[-1],
				"frequency": "Once",
				"interval": 1,
				"recurrence_unit": "Days",
				"template": first_item["template"],
				"supervisor": supervisor,
				"uom": first_item["uom"],
				"qty_per_occurrence": first_item["qty_per_occurrence"],
				"schedule_date": dates[0],
				"items": item_rows,
				"responsibilities": [
					{
						"doctype": RESPONSIBILITY_DOCTYPE,
						"supervisor": supervisor,
						"work_area": work_area,
						"status": "Planned",
						"percent_completed": 0,
					}
				],
			}
		)
	if not payloads:
		if skipped_items:
			raise NoSchedulableItemsError(skipped_items)
		raise ValueError("No positive daily quantities were found in any Fabrication section.")
	return payloads


def _is_module_box_workbook(workbook_path: str) -> bool:
	workbook = load_workbook(workbook_path, data_only=True, read_only=True)
	try:
		for worksheet in workbook.worksheets:
			for row_number, row in enumerate(
				worksheet.iter_rows(min_row=1, max_row=12, values_only=True), start=1
			):
				if not row or str(row[0] or "").strip().casefold() not in {"m box", "module box"}:
					continue
				for later_row in worksheet.iter_rows(
					min_row=row_number + 1, max_row=row_number + 12, values_only=True
				):
					if len(later_row) > 1 and re.fullmatch(
						r"\s*\d+\s*[xX×]\s*\d+\s*", str(later_row[1] or "")
					):
						return True
		return False
	finally:
		workbook.close()


def generate_schedule_payloads(
	workbook_path: str,
	year: int,
	company: str = "SRV Electricals",
	supervisor: str = "amanbess000@gmail.com",
	supervisor_name: str = "Aman",
	work_area: str = "Fabrication",
	brand_attribute: str = "Brand",
	brand_map: dict[str, str] | None = None,
	month_override: int | str | None = "DEC",
) -> tuple[list[dict], list[dict]]:
	"""Generate one or more draft payloads from a supported production workbook."""
	path = Path(workbook_path)
	if not path.is_file():
		raise FileNotFoundError(f"Workbook not found: {path}")
	skipped_items = []
	if _is_module_box_workbook(str(path)):
		return [
			generate_schedule_payload(
				str(path),
				year,
				company=company,
				supervisor=supervisor,
				supervisor_label=supervisor_name,
				work_area=work_area,
				brand_attribute=brand_attribute,
				brand_map=brand_map,
				month_override=month_override,
				skipped_items=skipped_items,
			)
		], skipped_items
	payloads = _generic_schedule_payloads(
		str(path),
		year,
		company,
		supervisor,
		supervisor_name,
		work_area,
		brand_attribute,
		brand_map,
		month_override,
		skipped_items,
	)
	return payloads, skipped_items


def write_payload(output_path: str, **kwargs) -> str:
	"""Write a generated schedule payload as readable UTF-8 JSON."""
	payload = generate_schedule_payload(**kwargs)
	path = Path(output_path)
	path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
	return str(path)


def _json_mapping(value: str, argument: str) -> dict[str, str]:
	try:
		mapping = json.loads(value)
	except json.JSONDecodeError as exc:
		raise argparse.ArgumentTypeError(f"{argument} must be a JSON object.") from exc
	if not isinstance(mapping, dict) or not all(
		isinstance(key, str) and isinstance(item, str) for key, item in mapping.items()
	):
		raise argparse.ArgumentTypeError(f"{argument} must be a JSON object with string keys and values.")
	return mapping


def main(argv: list[str] | None = None) -> None:
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--site", required=True, help="Frappe site name")
	parser.add_argument("--workbook", required=True, help="Path to the .xlsx schedule")
	parser.add_argument("--year", required=True, type=int, help="Calendar year for the sheet dates")
	parser.add_argument(
		"--template-map",
		required=True,
		type=lambda value: _json_mapping(value, "--template-map"),
		help='JSON mapping of worksheet sizes to Item templates, e.g. \'{"3x3":"MB 480"}\'',
	)
	parser.add_argument(
		"--brand-map",
		default={},
		type=lambda value: _json_mapping(value, "--brand-map"),
		help='Optional JSON mapping of worksheet brand codes to Brand attribute values',
	)
	parser.add_argument("--output", required=True, help="Path for the generated JSON payload")
	parser.add_argument("--company", default="SRV Electricals")
	parser.add_argument("--supervisor", default="amanbess000@gmail.com")
	parser.add_argument("--work-area", default="Fabrication")
	parser.add_argument("--brand-attribute", default="Brand")
	parser.add_argument("--month", dest="month_override")
	args = parser.parse_args(argv)

	bench_root = Path(__file__).resolve().parents[3]
	original_cwd = Path.cwd()
	workbook_path = Path(args.workbook).expanduser()
	if not workbook_path.is_absolute():
		workbook_path = original_cwd / workbook_path
	output_path = Path(args.output).expanduser()
	if not output_path.is_absolute():
		output_path = original_cwd / output_path
	sites_path = bench_root / "sites"
	os.chdir(sites_path)
	try:
		frappe.init(site=args.site, sites_path=str(sites_path))
		try:
			frappe.connect()
			output_path = write_payload(
				str(output_path),
				workbook_path=str(workbook_path),
				year=args.year,
				template_map=args.template_map,
				company=args.company,
				supervisor=args.supervisor,
				work_area=args.work_area,
				brand_attribute=args.brand_attribute,
				brand_map=args.brand_map,
				month_override=args.month_override,
			)
			print(f"Schedule payload written to {output_path}")
		finally:
			frappe.destroy()
	finally:
		os.chdir(original_cwd)


if __name__ == "__main__":
	main()