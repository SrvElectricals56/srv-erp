from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from openpyxl import Workbook

from script import dispatch_schedule_json_provider as provider
from srv_erp.production import import_api


class TestDispatchScheduleJsonProvider(TestCase):
	class WorksheetWithoutDimension:
		max_row = None

		def __init__(self, rows):
			self.rows = rows

		def iter_rows(self, min_row=1, max_row=None, values_only=False):
			end_row = max_row or len(self.rows)
			yield from self.rows[min_row - 1 : end_row]

	def append_fabrication_matrix(self, sheet, title, product, brand, quantities=None):
		quantities = quantities or {}
		sheet.append([title])
		sheet.append(["FAN BOX", "NOV", *range(1, 31), "OCT", *range(25, 32)])
		row = [product, brand, *([None] * 38)]
		for column, quantity in quantities.items():
			row[column] = quantity
		sheet.append(row)

	def make_sheet(self, month="NOV"):
		workbook = Workbook()
		sheet = workbook.active
		sheet.title = "Sheet5"
		sheet.append(["M BOX", None, month, *range(1, 32), None])
		sheet.append([None, None, None, *["Mon"] * 31, None])
		sheet.append(["DRAW", "3x3", "MRR", None, 720, None, None, None, None, None, None, None])
		sheet.append([None, None, "PLANE", 2000, None, None, None, None, None, None, None, None])
		sheet.append([None, "4x3", "TMT", None, None, 333.5, None, None, None, None, None, None])
		sheet.append(["TOTAL", None, None, *([0] * 32)])
		return workbook, sheet

	def test_reads_daily_quantities_and_carries_size_groups(self):
		workbook, sheet = self.make_sheet()
		try:
			month, rows = provider.parse_module_box_sheet(sheet, 2026)
		finally:
			workbook.close()

		self.assertEqual(month, 11)
		self.assertEqual(
			rows,
			[
				{"size": "3x3", "brand": "MRR", "date": "2026-11-02", "qty": 720},
				{"size": "3x3", "brand": "PLANE", "date": "2026-11-01", "qty": 2000},
				{"size": "4x3", "brand": "TMT", "date": "2026-11-03", "qty": 333.5},
			],
		)

	def test_module_box_detection_supports_worksheets_without_dimension_metadata(self):
		worksheet = self.WorksheetWithoutDimension(
			[
				("M BOX", None),
				(None, "3x3"),
			]
		)
		workbook = SimpleNamespace(worksheets=[worksheet], close=Mock())
		with patch.object(provider, "load_workbook", return_value=workbook):
			self.assertTrue(provider._is_module_box_workbook("workbook.xlsx"))
		workbook.close.assert_called_once_with()

	def test_uses_sheet_month_and_rejects_quantity_on_nonexistent_day(self):
		workbook, sheet = self.make_sheet("FEB")
		try:
			sheet.cell(row=3, column=34, value=10)
			with self.assertRaisesRegex(ValueError, "February has only 28 days"):
				provider.parse_module_box_sheet(sheet, 2026)
		finally:
			workbook.close()

	def test_leap_year_allows_february_29(self):
		workbook, sheet = self.make_sheet("FEB")
		try:
			sheet.cell(row=3, column=32, value=12)
			month, rows = provider.parse_module_box_sheet(sheet, 2028)
		finally:
			workbook.close()

		self.assertEqual(month, 2)
		self.assertIn(date(2028, 2, 29).isoformat(), [row["date"] for row in rows])

	def test_discovers_template_by_item_group_and_dimension(self):
		items = [
			SimpleNamespace(name="MB 490", item_name="3x3 Draw"),
			SimpleNamespace(name="MB 491", item_name="4x3 Draw"),
		]
		with patch.object(provider.frappe, "get_all", return_value=items) as get_all:
			mapping = provider._discover_template_map({"3x3", "4x3"}, "Module Box Draw PC")

		self.assertEqual(mapping, {"3x3": "MB 490", "4x3": "MB 491"})
		self.assertEqual(get_all.call_args.kwargs["filters"]["item_group"], "Module Box Draw PC")

	def test_duplicate_brand_variants_prefer_exact_canonical_item_code(self):
		variants = [
			SimpleNamespace(name="MB 495-MRR", variant_of="MB 495", item_name="8x6 Draw - MRR", stock_uom="PC"),
			SimpleNamespace(
				name="MB 495-MRR-GREY",
				variant_of="MB 495",
				item_name="8x6 Draw - MRR - Grey",
				stock_uom="PC",
			),
		]
		attributes = [
			SimpleNamespace(parent="MB 495-MRR", attribute_value="MRR"),
			SimpleNamespace(parent="MB 495-MRR-GREY", attribute_value="MRR"),
		]
		with patch.object(provider.frappe, "get_all", side_effect=[variants, attributes]):
			resolved, conflicts = provider._load_variants(
				{"pc:8x6": SimpleNamespace(name="MB 495")}, "Brand"
			)

		self.assertEqual(resolved[("MB 495", "mrr")].name, "MB 495-MRR")
		self.assertEqual(conflicts, {})

	def test_builds_doctype_payload_and_leaves_plane_variant_blank(self):
		workbook, _ = self.make_sheet()
		with TemporaryDirectory() as directory:
			path = Path(directory) / "draw.xlsx"
			workbook.save(path)
			workbook.close()

			template_3x3 = SimpleNamespace(
				name="MB 480", item_name="Module Box 3x3", stock_uom="Nos", disabled=0, has_variants=1
			)
			template_4x3 = SimpleNamespace(
				name="MB 600", item_name="Module Box 4x3", stock_uom="Nos", disabled=0, has_variants=1
			)
			variants = {
				("MB 480", "mrr"): SimpleNamespace(
					name="MB 480-MRR", item_name="Module Box 3x3 MRR", stock_uom="Nos"
				),
				("MB 600", "tmt"): SimpleNamespace(
					name="MB 600-TMT", item_name="Module Box 4x3 TMT", stock_uom="Nos"
				),
			}
			with (
				patch.object(provider.frappe, "db", SimpleNamespace(exists=lambda *args: True), create=True),
				patch.object(provider, "_load_templates", return_value={"3x3": template_3x3, "4x3": template_4x3}),
				patch.object(provider, "_load_brand_values", return_value={"mrr": "MRR", "tmt": "TMT"}),
				patch.object(provider, "_load_variants", return_value=(variants, {})),
				patch.object(provider, "_user_title", return_value="Aman"),
			):
				payload = provider.generate_schedule_payload(
					str(path),
					2026,
					{"3x3": "MB 480", "4x3": "MB 600"},
				)

		self.assertEqual(payload["title"], "Nov - Draw Module Box - Aman")
		self.assertEqual(payload["doctype"], "SRV Production Schedule")
		self.assertEqual(payload["responsibilities"][0]["work_area"], "Fabrication")
		self.assertEqual(len(payload["items"]), 3)
		plane = next(row for row in payload["items"] if row["item_code"] == "")
		self.assertEqual(plane["template"], "MB 480")
		self.assertEqual(plane["from_date"], plane["to_date"])
		self.assertEqual(plane["frequency"], "Once")
		self.assertEqual(plane["qty_per_occurrence"], 2000)

	def test_skips_ambiguous_brand_rows_and_keeps_valid_rows(self):
		workbook, _ = self.make_sheet()
		with TemporaryDirectory() as directory:
			path = Path(directory) / "draw.xlsx"
			workbook.save(path)
			workbook.close()

			templates = {
				"MB 480": SimpleNamespace(
					name="MB 480", item_name="Module Box 3x3", stock_uom="Nos", disabled=0, has_variants=1
				),
				"MB 600": SimpleNamespace(
					name="MB 600", item_name="Module Box 4x3", stock_uom="Nos", disabled=0, has_variants=1
				),
			}
			variants = {
				("MB 600", "tmt"): SimpleNamespace(
					name="MB 600-TMT", item_name="Module Box 4x3 TMT", stock_uom="Nos"
				)
			}
			conflicts = {
				("MB 480", "mrr"): "Ambiguous enabled MRR variants: MB 480-MRR, MB 480-MRR-GREY"
			}
			skipped_items = []
			with (
				patch.object(provider.frappe, "db", SimpleNamespace(exists=lambda *args: True), create=True),
				patch.object(
					provider,
					"_discover_template_map",
					side_effect=lambda sizes, group: {
						size: {"3x3": "MB 480", "4x3": "MB 600"}[size] for size in sizes
					},
				),
				patch.object(
					provider,
					"_load_templates",
					side_effect=lambda mapping, sizes: {size: templates[mapping[size]] for size in sizes},
				),
				patch.object(provider, "_load_brand_values", return_value={"mrr": "MRR", "tmt": "TMT"}),
				patch.object(provider, "_load_variants", return_value=(variants, conflicts)),
				patch.object(provider, "_user_title", return_value="Aman"),
			):
				payload = provider.generate_schedule_payload(
					str(path), 2026, month_override="DEC", skipped_items=skipped_items
				)

		self.assertEqual(len(payload["items"]), 2)
		self.assertEqual(len(skipped_items), 1)
		self.assertEqual(skipped_items[0]["brand"], "MRR")
		self.assertEqual(skipped_items[0]["template"], "MB 480")
		self.assertEqual(skipped_items[0]["date"], "2026-12-02")
		self.assertIn("Ambiguous", skipped_items[0]["reason"])

	def test_mrr_gp_uses_gp_template_and_dec_override(self):
		workbook, sheet = self.make_sheet()
		sheet.cell(row=3, column=3, value="MRR GP")
		with TemporaryDirectory() as directory:
			path = Path(directory) / "draw.xlsx"
			workbook.save(path)
			workbook.close()

			templates = {
				"MB 490": SimpleNamespace(
					name="MB 490", item_name="3x3 Draw", stock_uom="PC", disabled=0, has_variants=1
				),
				"MB 491": SimpleNamespace(
					name="MB 491", item_name="4x3 Draw", stock_uom="PC", disabled=0, has_variants=1
				),
				"MB 490 GP": SimpleNamespace(
					name="MB 490 GP", item_name="3x3 Draw GP", stock_uom="PC", disabled=0, has_variants=1
				),
			}
			variants = {
				("MB 490 GP", "mrr"): SimpleNamespace(
					name="MB 490 GP-MRR", item_name="3x3 Draw GP - MRR", stock_uom="PC"
				),
				("MB 491", "tmt"): SimpleNamespace(
					name="MB 491-TMT", item_name="4x3 Draw - TMT", stock_uom="PC"
				),
			}
			with (
				patch.object(provider.frappe, "db", SimpleNamespace(exists=lambda *args: True), create=True),
				patch.object(
					provider,
					"_discover_template_map",
					side_effect=lambda sizes, group: {
						size: (
							"MB 490 GP"
							if group == "Module Box Draw GP"
							else {"3x3": "MB 490", "4x3": "MB 491"}[size]
						)
						for size in sizes
					},
				),
				patch.object(
					provider,
					"_load_templates",
					side_effect=lambda mapping, sizes: {size: templates[mapping[size]] for size in sizes},
				),
				patch.object(provider, "_load_brand_values", return_value={"mrr": "MRR", "tmt": "TMT"}),
				patch.object(provider, "_load_variants", return_value=(variants, {})),
				patch.object(provider, "_user_title", return_value="Aman"),
			):
				payload = provider.generate_schedule_payload(
					str(path), 2026, month_override="DEC"
				)

		gp_item = next(row for row in payload["items"] if row["item_code"] == "MB 490 GP-MRR")
		self.assertEqual(payload["title"], "Dec - Draw Module Box - Aman")
		self.assertEqual(gp_item["template"], "MB 490 GP")
		self.assertEqual(gp_item["from_date"], "2026-12-02")
		self.assertEqual(gp_item["to_date"], "2026-12-02")

	def test_cli_initializes_from_sites_directory_and_restores_relative_paths(self):
		original_cwd = Path.cwd()
		sites_path = Path(provider.__file__).resolve().parents[3] / "sites"
		with (
			patch.object(provider.os, "chdir") as change_directory,
			patch.object(provider.frappe, "init") as init,
			patch.object(provider.frappe, "connect") as connect,
			patch.object(provider.frappe, "destroy") as destroy,
			patch.object(provider, "write_payload", return_value="module box draw.json") as write_payload,
		):
			provider.main(
				[
					"--site",
					"local",
					"--workbook",
					"Module Box Draw DEC.xlsx",
					"--year",
					"2026",
					"--template-map",
					'{"3x3":"MB 480"}',
					"--output",
					"module box draw.json",
				]
			)

		self.assertEqual(change_directory.call_args_list, [call(sites_path), call(original_cwd)])
		self.assertEqual(init.call_args.kwargs["sites_path"], str(sites_path))
		self.assertTrue(write_payload.call_args.kwargs["workbook_path"].endswith("Module Box Draw DEC.xlsx"))
		self.assertTrue(write_payload.call_args.args[0].endswith("module box draw.json"))
		connect.assert_called_once_with()
		destroy.assert_called_once_with()

	def test_api_inserts_schedule_from_an_uploaded_workbook(self):
		with TemporaryDirectory() as directory:
			workbook_path = Path(directory) / "draw.xlsx"
			workbook_path.write_bytes(b"test")
			file_doc = SimpleNamespace(
				file_name="draw.xlsx",
				get_full_path=lambda: str(workbook_path),
				check_permission=lambda permission: self.assertEqual(permission, "read"),
			)
			schedule = SimpleNamespace(
				name="schedule-1",
				title="Dec - Draw Module Box - Aman",
				status="Draft",
				items=[{}, {}],
				occurrence_count=4,
				insert=Mock(),
			)
			second_schedule = SimpleNamespace(
				name="schedule-2",
				title="Dec - Concealed Box Joint - Aman (AGK)",
				status="Draft",
				items=[{}],
				occurrence_count=2,
				insert=Mock(),
			)
			db = SimpleNamespace(
				exists=lambda doctype, filters: "file-1" if doctype == "File" else False,
				get_value=lambda *args: None,
			)
			with (
				patch.object(
					import_api.frappe.local, "flags", SimpleNamespace(in_test=True), create=True
				),
				patch.object(import_api.frappe, "db", db, create=True),
				patch.object(
					import_api.frappe, "get_doc", side_effect=[file_doc, schedule, second_schedule]
				),
				patch.object(import_api, "require_planner"),
				patch.object(
					import_api,
					"generate_schedule_payloads",
					return_value=(
						[
							{"doctype": "SRV Production Schedule", "title": schedule.title},
							{"doctype": "SRV Production Schedule", "title": second_schedule.title},
						],
						[
							{
								"size": "8x6",
								"brand": "MRR",
								"date": "2026-12-01",
								"qty": 1,
								"template": "MB 495",
								"reason": "Ambiguous MRR variants",
							}
						],
					),
				) as generate_payload,
				patch.object(import_api, "_log_skipped_items") as log_skipped_items,
			):
				result = import_api.create_module_box_draw_schedule(
					"/private/files/draw.xlsx", "2026"
				)

		self.assertEqual(result["name"], "schedule-1")
		self.assertEqual(result["status"], "Draft")
		self.assertEqual(result["item_count"], 3)
		self.assertEqual(result["skipped_count"], 1)
		self.assertEqual(result["skipped_items"][0]["brand"], "MRR")
		self.assertEqual(result["schedule_count"], 2)
		self.assertEqual(result["schedules"][0]["name"], "schedule-1")
		self.assertEqual(result["schedules"][1]["name"], "schedule-2")
		self.assertEqual(generate_payload.call_args.args[0], str(workbook_path))
		self.assertEqual(generate_payload.call_args.kwargs["month_override"], "DEC")
		schedule.insert.assert_called_once_with()
		second_schedule.insert.assert_called_once_with()
		log_skipped_items.assert_called_once_with(result["skipped_items"])

	def test_fabrication_parser_uses_december_and_sums_duplicate_day_columns(self):
		workbook = Workbook()
		sheet = workbook.active
		sheet.title = "Sheet2"
		self.append_fabrication_matrix(
			sheet,
			"FABRICATION Fanbox Draw",
			'FC 2.5" 20/50 PC',
			"SRV",
			{2: 5, 26: 4, 33: 6},
		)
		sharing = workbook.create_sheet("Sheet5")
		self.append_fabrication_matrix(
			sharing, "SHARING", 'FC 2.5" 20/50 PC', "SRV", {2: 100}
		)
		with TemporaryDirectory() as directory:
			path = Path(directory) / "Fan Box Draw DEC.xlsx"
			workbook.save(path)
			workbook.close()

			month, sections = provider._parse_fabrication_workbook(str(path), 2026, "DEC")

		self.assertEqual(month, 12)
		self.assertEqual(len(sections), 1)
		self.assertEqual(sections[0]["category"], "Fan Box Draw")
		self.assertEqual(
			sections[0]["rows"],
			[
				{"product": 'FC 2.5" 20/50 PC', "brand": "SRV", "date": "2026-12-01", "qty": 5},
				{"product": 'FC 2.5" 20/50 PC', "brand": "SRV", "date": "2026-12-25", "qty": 10},
			],
		)

	def test_concealed_joint_fabrication_people_become_separate_sections(self):
		workbook = Workbook()
		sohan = workbook.active
		sohan.title = "Sheet2"
		self.append_fabrication_matrix(
			sohan, "SOHAN LAL - FABRICATION", 'CC RG 3" 10/60 PC', "SRV", {2: 10}
		)
		sohan.append(["TOTAL"])
		self.append_fabrication_matrix(
			sohan, "AGK - FABRICATION", 'CC RG 3" 10/60 PC', "SRV", {2: 20}
		)
		karan = workbook.create_sheet("Sheet4")
		self.append_fabrication_matrix(
			karan, "KARAN - FABRICATION Concealed Joint", 'CC RG 3" 10/60 PC', "SRV", {2: 30}
		)
		with TemporaryDirectory() as directory:
			path = Path(directory) / "Conc Box Joint - DEC.xlsx"
			workbook.save(path)
			workbook.close()

			month, sections = provider._parse_fabrication_workbook(str(path), 2026, "DEC")
			template = SimpleNamespace(
				name="CB 314",
				item_name='CC RG 3" 10/60 PC',
				item_group="Conc. Box Round Ring",
				stock_uom="PC",
				disabled=0,
				has_variants=1,
			)
			variants = {
				("CB 314", "srv"): SimpleNamespace(
					name="CB 314-SRV", item_name='CC RG 3" 10/60 PC - SRV', stock_uom="PC"
				)
			}
			with (
				patch.object(provider.frappe, "db", SimpleNamespace(exists=lambda *args: True), create=True),
				patch.object(provider.frappe, "get_all", return_value=[template]),
				patch.object(provider, "_load_variants", return_value=(variants, {})),
				patch.object(provider, "_load_brand_values", return_value={"srv": "SRV"}),
			):
				payloads, skipped = provider.generate_schedule_payloads(
					str(path), 2026, month_override="DEC"
				)

		self.assertEqual(month, 12)
		self.assertEqual(
			{section["person"] for section in sections}, {"Sohan Lal", "AGK", "Karan"}
		)
		self.assertTrue(all(section["category"] == "Concealed Box Joint" for section in sections))
		self.assertEqual(
			{section["rows"][0]["qty"] for section in sections}, {10, 20, 30}
		)
		self.assertEqual(skipped, [])
		self.assertEqual(len(payloads), 3)
		self.assertEqual(
			{payload["title"] for payload in payloads},
			{
				"Dec - Concealed Box Joint - Aman (Sohan Lal)",
				"Dec - Concealed Box Joint - Aman (AGK)",
				"Dec - Concealed Box Joint - Aman (Karan)",
			},
		)
		self.assertTrue(all(payload["items"][0]["item_code"] == "CB 314-SRV" for payload in payloads))

	def test_concealed_draw_sheet_is_detected_as_fabrication(self):
		workbook = Workbook()
		sheet = workbook.active
		sheet.title = "Sheet2"
		self.append_fabrication_matrix(
			sheet,
			"FABRICATIONS Concealed Draw",
			'CD OCTA RG 2.5" 10/60 PC',
			"SRV",
			{2: 10},
		)
		with TemporaryDirectory() as directory:
			path = Path(directory) / "Conc Box Draw DEC.xlsx"
			workbook.save(path)
			workbook.close()

			month, sections = provider._parse_fabrication_workbook(str(path), 2026, "DEC")

		self.assertEqual(month, 12)
		self.assertEqual(len(sections), 1)
		self.assertEqual(sections[0]["category"], "Concealed Box Draw")
		self.assertEqual(sections[0]["rows"][0]["date"], "2026-12-01")

	def test_generic_payload_maps_variant_and_keeps_plane_item_code_empty(self):
		workbook = Workbook()
		sheet = workbook.active
		sheet.title = "Sheet2"
		self.append_fabrication_matrix(
			sheet,
			"FABRICATION Fanbox Joint",
			'FC 2.5" 20/50 PC',
			"SRV",
			{2: 5},
		)
		sheet.append(["", "PLANE", 7])
		with TemporaryDirectory() as directory:
			path = Path(directory) / "Fan Box Joint - DEC.xlsx"
			workbook.save(path)
			workbook.close()

			template = SimpleNamespace(
				name="FB 371",
				item_name='FC 2.5" 20/50 PC',
				item_group='Fan Box 2.5" & 3" Range',
				stock_uom="PC",
				disabled=0,
				has_variants=1,
			)
			variants = {
				("FB 371", "srv"): SimpleNamespace(
					name="FB 371-SRV", item_name='FC 2.5" 20/50 PC - SRV', stock_uom="PC"
				)
			}
			with (
				patch.object(provider.frappe, "db", SimpleNamespace(exists=lambda *args: True), create=True),
				patch.object(provider.frappe, "get_all", return_value=[template]),
				patch.object(provider, "_load_variants", return_value=(variants, {})),
				patch.object(provider, "_load_brand_values", return_value={"srv": "SRV"}),
			):
				payloads, skipped = provider.generate_schedule_payloads(
					str(path), 2026, month_override="DEC"
				)

		self.assertEqual(skipped, [])
		self.assertEqual(len(payloads), 1)
		self.assertEqual(payloads[0]["title"], "Dec - Fan Box Joint - Aman")
		self.assertEqual(len(payloads[0]["items"]), 2)
		self.assertEqual(
			{row["item_code"] for row in payloads[0]["items"]}, {"FB 371-SRV", ""}
		)
		self.assertEqual({row["from_date"] for row in payloads[0]["items"]}, {"2026-12-01"})
