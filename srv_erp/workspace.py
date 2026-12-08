import json

import frappe


MASTER_SECTION_ID = "srv-home-section-1"
MASTER_SPACER_ID = "srv-home-spacer-1"
ALERTS_SECTION_ID = "srv-home-section-alerts"
ALERTS_SPACER_ID = "srv-home-spacer-alerts"
HOME_DASHBOARD_BLOCK_ID = "srv-home-dashboard"
HOME_DASHBOARD_BLOCK_NAME = "Home Dashboard"
HOME_DASHBOARD_ALLOWED_ROLES = ("System Manager", "Administrator")
HOME_DASHBOARD_BLOCK_HTML = '<div class="srv-home-dashboard-root"></div>'
HOME_DASHBOARD_BLOCK_SCRIPT = """
(function mountDashboard(attempts) {
	if (window.srv_erp && window.srv_erp.home_dashboard && window.srv_erp.home_dashboard.mount) {
		window.srv_erp.home_dashboard.mount(root_element);
		return;
	}
	if (attempts > 0) {
		setTimeout(function () {
			mountDashboard(attempts - 1);
		}, 50);
	}
})(20);
""".strip()

HOME_MASTER_SHORTCUTS = (
	{
		"label": "Sales Order Items",
		"type": "Page",
		"link_to": "sales-order-items",
	},
)

HOME_ALERTS_SHORTCUTS = (
	{
		"label": "Low Balance",
		"type": "DocType",
		"link_to": "Safety Stock Alert",
		"doc_view": "List",
		"stats_filter": '{"status": "Open"}',
		"color": "Orange",
		"format": "{} Open",
	},
)

LEGACY_ALERTS_SHORTCUTS = {"Notifications"}

HOME_WORKSPACE_SHORTCUTS = (
	
	("Item", "DocType", "Item"),
	("Customer", "DocType", "Customer"),
	("Supplier", "DocType", "Supplier"),
	("Purchase Order", "DocType", "Purchase Order"),
	("Stock Ledger", "Report", "Stock Ledger"),
	("Stock Balance", "Report", "Stock Balance"),
	("Item Cost Analysis", "Report", "Item Cost Analysis"),
)

HOME_WORKSPACE_REMOVED_SHORTCUTS = {
	"Sales Invoice",
	"Quotation",
	"Lead",
	"Purchase Invoice",
	"Material Request",
	"Stock Dashboard",
	*LEGACY_ALERTS_SHORTCUTS,
}


def _find_alerts_section_index(content: list) -> int:
	for index, block in enumerate(content):
		if not isinstance(block, dict):
			continue
		if block.get("id") == "srv-home-section-2":
			return index
		if block.get("type") == "header" and "Vouchers" in str(block.get("data", {}).get("text", "")):
			return index
	return len(content)


def _find_master_section_bounds(content: list) -> tuple[int | None, int | None]:
	section_idx = next(
		(
			i
			for i, b in enumerate(content)
			if isinstance(b, dict)
			and (
				b.get("id") == MASTER_SECTION_ID
				or (b.get("type") == "header" and "Master" in str(b.get("data", {}).get("text", "")))
			)
		),
		None,
	)
	if section_idx is None:
		return None, None

	spacer_idx = next(
		(
			i
			for i, b in enumerate(content)
			if i > section_idx
			and isinstance(b, dict)
			and (b.get("id") == MASTER_SPACER_ID or b.get("type") in ("spacer", "header"))
		),
		len(content),
	)
	return section_idx, spacer_idx


def _ensure_master_section_shortcuts(content: list) -> bool:
	changed = False
	master_labels = {entry["label"] for entry in HOME_MASTER_SHORTCUTS}
	section_idx, spacer_idx = _find_master_section_bounds(content)

	cleaned = []
	for index, block in enumerate(content):
		is_master_shortcut = (
			isinstance(block, dict)
			and block.get("type") == "shortcut"
			and block.get("data", {}).get("shortcut_name") in master_labels
		)
		in_master_section = (
			section_idx is not None
			and spacer_idx is not None
			and section_idx < index < spacer_idx
		)
		if is_master_shortcut and not in_master_section:
			changed = True
			continue
		cleaned.append(block)

	if changed:
		content[:] = cleaned
		section_idx, spacer_idx = _find_master_section_bounds(content)

	if section_idx is None:
		content[0:0] = [
			{
				"id": MASTER_SECTION_ID,
				"type": "header",
				"data": {"text": '<span class="h4 srv-erp-home-master-title"><b>Master</b></span>', "col": 12},
			},
			{
				"id": MASTER_SPACER_ID,
				"type": "spacer",
				"data": {"col": 12},
			},
		]
		section_idx, spacer_idx = 0, 1
		changed = True

	existing_blocks = {
		block.get("data", {}).get("shortcut_name")
		for block in content
		if isinstance(block, dict) and block.get("type") == "shortcut"
	}
	insert_at = spacer_idx if spacer_idx is not None else section_idx + 1
	for entry in HOME_MASTER_SHORTCUTS:
		label = entry["label"]
		if label not in existing_blocks:
			content.insert(
				insert_at,
				{
					"id": f"srv-home-{frappe.scrub(label)}",
					"type": "shortcut",
					"data": {"shortcut_name": label, "col": 3},
				},
			)
			insert_at += 1
			changed = True

	return changed


def _ensure_alerts_section(content: list) -> bool:
	changed = False
	alerts_labels = {entry["label"] for entry in HOME_ALERTS_SHORTCUTS}
	vouchers_index = _find_alerts_section_index(content)

	# Remove any prior placement of alert shortcuts outside the Alerts & Notifications section
	# (for example, when Notifications lived inside the Master section).
	section_idx = next(
		(i for i, b in enumerate(content) if isinstance(b, dict) and b.get("id") == ALERTS_SECTION_ID),
		None,
	)
	spacer_idx = next(
		(i for i, b in enumerate(content) if isinstance(b, dict) and b.get("id") == ALERTS_SPACER_ID),
		None,
	)

	cleaned = []
	for index, block in enumerate(content):
		is_alert_shortcut = (
			isinstance(block, dict)
			and block.get("type") == "shortcut"
			and block.get("data", {}).get("shortcut_name") in alerts_labels
		)
		in_alerts_section = (
			section_idx is not None
			and spacer_idx is not None
			and section_idx < index < spacer_idx
		)
		if is_alert_shortcut and not in_alerts_section:
			changed = True
			continue
		cleaned.append(block)

	if changed:
		content[:] = cleaned
		vouchers_index = _find_alerts_section_index(content)
		section_idx = next(
			(i for i, b in enumerate(content) if isinstance(b, dict) and b.get("id") == ALERTS_SECTION_ID),
			None,
		)

	if section_idx is None:
		content[vouchers_index:vouchers_index] = [
			{
				"id": ALERTS_SECTION_ID,
				"type": "header",
				"data": {"text": '<span class="h4"><b>Alerts &amp; Notifications</b></span>', "col": 12},
			},
			{
				"id": ALERTS_SPACER_ID,
				"type": "spacer",
				"data": {"col": 12},
			},
		]
		section_idx = vouchers_index
		changed = True

	existing_blocks = {
		block.get("data", {}).get("shortcut_name")
		for block in content
		if isinstance(block, dict) and block.get("type") == "shortcut"
	}
	insert_at = section_idx + 1
	for entry in HOME_ALERTS_SHORTCUTS:
		label = entry["label"]
		if label not in existing_blocks:
			content.insert(
				insert_at,
				{
					"id": f"srv-home-{frappe.scrub(label)}",
					"type": "shortcut",
					"data": {"shortcut_name": label, "col": 3},
				},
			)
			insert_at += 1
			changed = True

	return changed


def _upsert_workspace_shortcuts(workspace, content, entries, existing_rows, existing_blocks, insert_at):
	changed = False
	for entry in entries:
		label = entry["label"]
		if label not in existing_rows:
			workspace.append("shortcuts", entry)
			existing_rows.add(label)
			changed = True

		if label not in existing_blocks:
			content.insert(
				insert_at,
				{
					"id": f"srv-home-{frappe.scrub(label)}",
					"type": "shortcut",
					"data": {"shortcut_name": label, "col": 3},
				},
			)
			insert_at += 1
			existing_blocks.add(label)
			changed = True
	return changed, insert_at


def _ensure_home_dashboard_custom_html_block() -> None:
	if not frappe.db.exists("DocType", "Custom HTML Block"):
		return

	expected_roles = list(HOME_DASHBOARD_ALLOWED_ROLES)
	if frappe.db.exists("Custom HTML Block", HOME_DASHBOARD_BLOCK_NAME):
		block_doc = frappe.get_doc("Custom HTML Block", HOME_DASHBOARD_BLOCK_NAME)
		current_roles = [row.role for row in (block_doc.get("roles") or [])]
		if (
			block_doc.html == HOME_DASHBOARD_BLOCK_HTML
			and (block_doc.script or "") == HOME_DASHBOARD_BLOCK_SCRIPT
			and (block_doc.style or "") == ""
			and int(block_doc.private or 0) == 0
			and current_roles == expected_roles
		):
			return
		block_doc.html = HOME_DASHBOARD_BLOCK_HTML
		block_doc.script = HOME_DASHBOARD_BLOCK_SCRIPT
		block_doc.style = ""
		block_doc.private = 0
		block_doc.set("roles", [{"role": role} for role in expected_roles])
		block_doc.save(ignore_permissions=True)
		return

	frappe.get_doc(
		{
			"doctype": "Custom HTML Block",
			"name": HOME_DASHBOARD_BLOCK_NAME,
			"private": 0,
			"html": HOME_DASHBOARD_BLOCK_HTML,
			"script": HOME_DASHBOARD_BLOCK_SCRIPT,
			"style": "",
			"roles": [{"role": role} for role in expected_roles],
		}
	).insert(ignore_permissions=True)


def _ensure_home_dashboard_block(workspace, content: list) -> bool:
	_ensure_home_dashboard_custom_html_block()
	changed = False

	has_custom_block_row = any(
		row.custom_block_name == HOME_DASHBOARD_BLOCK_NAME
		for row in (workspace.get("custom_blocks") or [])
	)
	if not has_custom_block_row:
		workspace.append(
			"custom_blocks",
			{
				"custom_block_name": HOME_DASHBOARD_BLOCK_NAME,
				"label": HOME_DASHBOARD_BLOCK_NAME,
			},
		)
		changed = True

	expected_block = {
		"id": HOME_DASHBOARD_BLOCK_ID,
		"type": "custom_block",
		"data": {"custom_block_name": HOME_DASHBOARD_BLOCK_NAME, "col": 12},
	}
	if content and content[0] == expected_block:
		return changed

	filtered = [
		block
		for block in content
		if not (
			isinstance(block, dict)
			and (
				block.get("id") == HOME_DASHBOARD_BLOCK_ID
				or (
					block.get("type") == "custom_block"
					and block.get("data", {}).get("custom_block_name") == HOME_DASHBOARD_BLOCK_NAME
				)
			)
		)
	]
	filtered.insert(0, expected_block)
	content[:] = filtered
	return True


def ensure_home_workspace_shortcuts():
	"""Add SRV's primary transaction shortcuts to Home without duplicating user content."""
	if not frappe.db.exists("Workspace", "Home"):
		return

	workspace = frappe.get_doc("Workspace", "Home")
	content = frappe.parse_json(workspace.content or "[]")
	if not isinstance(content, list):
		content = []

	changed = False
	if _ensure_home_dashboard_block(workspace, content):
		changed = True
	for row in list(workspace.shortcuts):
		if row.label in HOME_WORKSPACE_REMOVED_SHORTCUTS:
			workspace.remove(row)
			changed = True

	filtered_content = [
		block
		for block in content
		if not (
			isinstance(block, dict)
			and block.get("type") == "shortcut"
			and block.get("data", {}).get("shortcut_name") in HOME_WORKSPACE_REMOVED_SHORTCUTS
		)
	]
	if len(filtered_content) != len(content):
		content = filtered_content
		changed = True

	existing_rows = {row.label: row for row in workspace.shortcuts}
	for entry in (*HOME_MASTER_SHORTCUTS, *HOME_ALERTS_SHORTCUTS):
		if entry.get("type") == "Page" and not frappe.db.exists("Page", entry["link_to"]):
			frappe.reload_doc("srv_erp", "page", frappe.scrub(entry["link_to"]), force=True)
		existing_row = existing_rows.get(entry["label"])
		if existing_row is None:
			row = workspace.append("shortcuts", entry)
			existing_rows[entry["label"]] = row
			changed = True
		elif existing_row.type != entry["type"] or existing_row.link_to != entry["link_to"]:
			existing_row.type = entry["type"]
			existing_row.link_to = entry["link_to"]
			changed = True

	if _ensure_master_section_shortcuts(content):
		changed = True

	if _ensure_alerts_section(content):
		changed = True

	existing_blocks = {
		block.get("data", {}).get("shortcut_name")
		for block in content
		if isinstance(block, dict) and block.get("type") == "shortcut"
	}

	insert_at = next(
		(
			index
			for index, block in enumerate(content)
			if isinstance(block, dict)
			and block.get("data", {}).get("shortcut_name") == "Leaderboard"
		),
		len(content),
	)

	tx_entries = [
		{"label": label, "type": shortcut_type, "link_to": link_to}
		for label, shortcut_type, link_to in HOME_WORKSPACE_SHORTCUTS
	]
	tx_changed, _ = _upsert_workspace_shortcuts(
		workspace,
		content,
		tx_entries,
		set(existing_rows),
		existing_blocks,
		insert_at,
	)
	changed = changed or tx_changed

	if not changed:
		return

	workspace.content = json.dumps(content, separators=(",", ":"))
	was_in_patch = frappe.flags.in_patch
	frappe.flags.in_patch = True
	try:
		workspace.save(ignore_permissions=True)
	finally:
		frappe.flags.in_patch = was_in_patch
	frappe.clear_cache()
