"""Whitelisted API for fetching Sales Order items with stock quantities."""

import math

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, sbool

CLOSED_SALES_ORDER_STATUS = "Closed"
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 200
DELIVERY_PRIORITY_WINDOW_DAYS = 2


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=0,
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	warehouse=None,
	from_today=0,
	older_orders=0,
	shortage_only=1,
):
	"""Return paginated Sales Order items (by default only where available stock is less than pending qty)."""
	ctx = _prepare_query_context(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		warehouse=warehouse,
		from_today=from_today,
		older_orders=older_orders,
		shortage_only=_parse_bool_flag(shortage_only, default=True),
	)
	return _fetch_sales_order_items(ctx)


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items_v2(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=1,
	from_today=0,
	stock_status="pending",
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	item_group=None,
	item_group_id=None,
	warehouse=None,
):
	"""Return paginated Sales Order items with FIFO stock allocation and pending/completed split."""
	resolved_group = item_group if _clean_text(item_group) else item_group_id
	return _fetch_sales_order_items_v2(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		from_today=from_today,
		stock_status=stock_status,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		item_group=resolved_group,
		warehouse=warehouse,
		include_item_group_scope=bool(_clean_text(resolved_group)),
	)


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items_by_item_group_v2(
	item_group=None,
	item_group_id=None,
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=1,
	from_today=0,
	stock_status="pending",
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	warehouse=None,
):
	"""Return Item-Group-scoped Sales Order items with FIFO stock allocation and pending/completed split."""
	return _fetch_sales_order_items_v2(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		from_today=from_today,
		stock_status=stock_status,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		item_group=item_group if _clean_text(item_group) else item_group_id,
		warehouse=warehouse,
		include_item_group_scope=True,
	)


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items_by_item_group(
	item_group=None,
	item_group_id=None,
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=0,
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	warehouse=None,
	from_today=0,
	older_orders=0,
	shortage_only=1,
):
	"""Return paginated Sales Order items scoped to a permitted Item Group (shortage-only by default)."""
	ctx = _prepare_query_context(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		warehouse=warehouse,
		item_group=item_group if _clean_text(item_group) else item_group_id,
		from_today=from_today,
		older_orders=older_orders,
		include_item_group_scope=True,
		shortage_only=_parse_bool_flag(shortage_only, default=True),
	)
	return _fetch_sales_order_items(ctx)


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items_v2(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=1,
	from_today=0,
	stock_status="pending",
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	item_group=None,
	item_group_id=None,
	warehouse=None,
):
	"""Return paginated Sales Order items with FIFO stock allocation and pending/completed split."""
	resolved_group = item_group if _clean_text(item_group) else item_group_id
	return _fetch_sales_order_items_v2(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		from_today=from_today,
		stock_status=stock_status,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		item_group=resolved_group,
		warehouse=warehouse,
		include_item_group_scope=bool(_clean_text(resolved_group)),
	)


@frappe.whitelist()
@frappe.read_only()
def get_sales_order_items_by_item_group_v2(
	item_group=None,
	item_group_id=None,
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=1,
	from_today=0,
	stock_status="pending",
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	warehouse=None,
):
	"""Return Item-Group-scoped Sales Order items with FIFO stock allocation and pending/completed split."""
	return _fetch_sales_order_items_v2(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		from_today=from_today,
		stock_status=stock_status,
		search=search,
		customer=customer,
		item_code=item_code,
		item_name=item_name,
		item_group=item_group if _clean_text(item_group) else item_group_id,
		warehouse=warehouse,
		include_item_group_scope=True,
	)


@frappe.whitelist()
@frappe.read_only()
def get_items(
	item_group=None,
	item_group_id=None,
	search=None,
	page=1,
	page_size=0,
):
	"""Return enabled, non-template items permitted for the current user."""
	if not frappe.has_permission("Item", "read"):
		frappe.throw(_("You do not have permission to read Items."), frappe.PermissionError)

	page_num = max(cint(page), 1)
	raw_size = cint(page_size)
	size = min(raw_size, 500) if raw_size > 0 else 0
	offset = (page_num - 1) * size if size > 0 else 0

	group = _clean_text(item_group if _clean_text(item_group) else item_group_id)
	search_text = _clean_text(search)

	group_join = ""
	if group:
		if not frappe.has_permission("Item Group", "read"):
			frappe.throw(_("You do not have permission to read Item Groups."), frappe.PermissionError)
		permitted_ig_query = _build_permitted_item_group_query(item_group=group)
		if permitted_ig_query is None:
			return {
				"data": [],
				"pagination": _build_pagination(page_num, size, 0),
			}
		group_join = f"INNER JOIN ({permitted_ig_query}) permitted_ig ON permitted_ig.name = item.item_group"

	permitted_items_query = str(
		frappe.get_list(
			"Item",
			fields=["name"],
			filters={"disabled": 0, "has_variants": 0},
			order_by=None,
			limit_page_length=0,
			distinct=True,
			run=False,
		)
	).strip().rstrip(";")

	conditions = []
	params = {}
	if search_text:
		escaped = _escape_like(search_text)
		conditions.append("(item.name LIKE %(search)s OR COALESCE(item.item_name, '') LIKE %(search)s)")
		params["search"] = f"%{escaped}%"

	where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
	base_from = f"""
		FROM ({permitted_items_query}) permitted_item
		INNER JOIN `tabItem` item ON item.name = permitted_item.name
		{group_join}
		{where_clause}
	"""

	total_count = cint(frappe.db.sql(f"SELECT COUNT(*) {base_from}", params)[0][0])
	effective_size = size if size > 0 else total_count
	pagination = _build_pagination(page_num, effective_size, total_count)

	rows = []
	if total_count > 0 and (size == 0 or offset < total_count):
		limit_sql = "LIMIT %(limit)s OFFSET %(offset)s" if size > 0 else ""
		query_params = {**params, "limit": size, "offset": offset} if size > 0 else params
		rows = frappe.db.sql(
			f"""
			SELECT
				item.name AS item_code,
				COALESCE(NULLIF(item.item_name, ''), item.name) AS item_name,
				item.item_group,
				item.stock_uom
			{base_from}
			ORDER BY item_name ASC, item.name ASC
			{limit_sql}
			""",
			query_params,
			as_dict=True,
		)

	return {
		"data": rows,
		"pagination": pagination,
	}


@frappe.whitelist()
@frappe.read_only()
def get_grouped_item_sales_orders(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=0,
	search=None,
	customer=None,
	item_code=None,
	warehouse=None,
):
	"""Return underlying Sales Order items for the Desk grouped page modal."""
	ctx = _prepare_query_context(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		search=search,
		customer=customer,
		item_code=item_code,
		warehouse=warehouse,
		shortage_only=False,
	)
	return _fetch_sales_order_items(ctx)


def _fetch_sales_order_items(ctx):
	if ctx.empty_result:
		return {
			"data": [],
			"pagination": _build_pagination(ctx.page_num, ctx.size, 0),
		}

	total_count = cint(
		frappe.db.sql(f"SELECT COUNT(*) {ctx.base_from}", ctx.params)[0][0]
	)
	pagination = _build_pagination(ctx.page_num, ctx.size, total_count)

	rows = []
	if total_count > 0 and ctx.offset < total_count:
		raw_rows = frappe.db.sql(
			f"""
			SELECT
				so.name AS sales_order,
				soi.name AS sales_order_item,
				so.transaction_date,
				COALESCE(soi.delivery_date, so.delivery_date) AS delivery_date,
				so.status,
				so.company,
				so.customer,
				COALESCE(NULLIF(so.customer_name, ''), so.customer) AS customer_name,
				soi.item_code,
				COALESCE(NULLIF(soi.item_name, ''), soi.item_code) AS item_name,
				soi.uom,
				COALESCE(NULLIF(soi.stock_uom, ''), soi.uom) AS stock_uom,
				COALESCE(NULLIF(soi.conversion_factor, 0), 1) AS conversion_factor,
				COALESCE(NULLIF(soi.warehouse, ''), so.set_warehouse, '') AS warehouse,
				COALESCE(soi.qty, 0) AS so_requested_qty,
				COALESCE(soi.delivered_qty, 0) AS so_delivered_qty
			{ctx.base_from}
			ORDER BY
				COALESCE(soi.delivery_date, so.delivery_date) IS NULL ASC,
				COALESCE(soi.delivery_date, so.delivery_date) ASC,
				so.creation ASC,
				so.name ASC,
				soi.idx ASC,
				soi.name ASC
			LIMIT %(limit)s OFFSET %(offset)s
			""",
			{
				**ctx.params,
				"limit": ctx.size,
				"offset": ctx.offset,
			},
			as_dict=True,
		)
		stock_map = _fetch_bin_quantities(raw_rows, warehouse=ctx.warehouse)
		rows = [_serialize_row(row, stock_map, warehouse=ctx.warehouse) for row in raw_rows]

	return {
		"data": rows,
		"pagination": pagination,
	}


@frappe.whitelist()
@frappe.read_only()
def get_grouped_sales_order_items(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=0,
	search=None,
	customer=None,
	item_code=None,
	warehouse=None,
):
	"""Return paginated Sales Order items grouped by item with summed quantities."""
	ctx = _prepare_query_context(
		page=page,
		page_size=page_size,
		company=company,
		pending_only=pending_only,
		search=search,
		customer=customer,
		item_code=item_code,
		warehouse=warehouse,
	)

	group_cols = "soi.item_code, COALESCE(NULLIF(soi.stock_uom, ''), soi.uom), so.company"
	total_count = cint(
		frappe.db.sql(
			f"""
			SELECT COUNT(*) FROM (
				SELECT 1
				{ctx.base_from}
				GROUP BY {group_cols}
			) grouped_sales_items
			""",
			ctx.params,
		)[0][0]
	)
	pagination = _build_pagination(ctx.page_num, ctx.size, total_count)

	rows = []
	if total_count > 0 and ctx.offset < total_count:
		priority_cutoff_date = str(add_days(getdate(), DELIVERY_PRIORITY_WINDOW_DAYS))
		factor_expr = "COALESCE(NULLIF(soi.conversion_factor, 0), 1)"
		pending_so_expr = "GREATEST(COALESCE(soi.qty, 0) - COALESCE(soi.delivered_qty, 0), 0)"
		single_uom_expr = f"COUNT(DISTINCT CONCAT_WS('|', soi.uom, {factor_expr})) = 1"

		raw_rows = frappe.db.sql(
			f"""
			SELECT
				soi.item_code,
				COALESCE(NULLIF(item.item_name, ''), MAX(NULLIF(soi.item_name, '')), soi.item_code) AS item_name,
				so.company,
				COALESCE(NULLIF(soi.stock_uom, ''), soi.uom) AS stock_uom,
				COUNT(DISTINCT so.name) AS order_count,
				MIN(so.transaction_date) AS transaction_date,
				MIN(COALESCE(soi.delivery_date, so.delivery_date)) AS delivery_date,
				CASE WHEN {single_uom_expr} THEN MAX(soi.uom) END AS uom,
				CASE WHEN {single_uom_expr} THEN MAX({factor_expr}) END AS conversion_factor,
				CASE WHEN {single_uom_expr} THEN SUM(COALESCE(soi.qty, 0)) END AS so_requested_qty,
				CASE WHEN {single_uom_expr} THEN SUM(COALESCE(soi.delivered_qty, 0)) END AS so_delivered_qty,
				CASE WHEN {single_uom_expr} THEN SUM({pending_so_expr}) END AS so_pending_qty,
				SUM(COALESCE(soi.qty, 0) * {factor_expr}) AS requested_qty,
				SUM(COALESCE(soi.delivered_qty, 0) * {factor_expr}) AS delivered_qty,
				SUM({pending_so_expr} * {factor_expr}) AS pending_qty
			{ctx.base_from}
			GROUP BY {group_cols}, item.item_name
			ORDER BY
				CASE
					WHEN MIN(COALESCE(soi.delivery_date, so.delivery_date)) IS NOT NULL
						AND MIN(COALESCE(soi.delivery_date, so.delivery_date)) <= %(priority_cutoff_date)s
					THEN 0
					ELSE 1
				END ASC,
				MIN(so.creation) ASC,
				item_name ASC,
				soi.item_code ASC
			LIMIT %(limit)s OFFSET %(offset)s
			""",
			{
				**ctx.params,
				"priority_cutoff_date": priority_cutoff_date,
				"limit": ctx.size,
				"offset": ctx.offset,
			},
			as_dict=True,
		)
		stock_map = _fetch_bin_quantities(raw_rows, warehouse=ctx.warehouse)
		rows = [_serialize_grouped_row(row, stock_map, warehouse=ctx.warehouse) for row in raw_rows]

	return {
		"data": rows,
		"pagination": pagination,
	}


def _prepare_query_context(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=0,
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	warehouse=None,
	item_group=None,
	from_today=0,
	older_orders=0,
	include_item_group_scope=False,
	shortage_only=False,
):
	if not frappe.has_permission("Sales Order", "read"):
		frappe.throw(_("You do not have permission to read Sales Orders."), frappe.PermissionError)

	page_num = max(cint(page), 1)
	size = min(max(cint(page_size) or DEFAULT_PAGE_SIZE, 1), MAX_PAGE_SIZE)
	offset = (page_num - 1) * size

	company = _clean_text(company)
	search = _clean_text(search)
	customer = _clean_text(customer)
	item_code = _clean_text(item_code)
	item_name = _clean_text(item_name)
	warehouse = _clean_text(warehouse)
	item_group = _clean_text(item_group)
	only_pending = bool(sbool(pending_only))
	only_from_today = bool(sbool(from_today))
	only_older_orders = bool(sbool(older_orders))

	item_group_join = ""
	if include_item_group_scope:
		if not frappe.has_permission("Item Group", "read"):
			frappe.throw(_("You do not have permission to read Item Groups."), frappe.PermissionError)
		permitted_ig_query = _build_permitted_item_group_query(item_group=item_group)
		if permitted_ig_query is None:
			return frappe._dict(
				page_num=page_num,
				size=size,
				offset=offset,
				warehouse=warehouse,
				empty_result=True,
				base_from="",
				params={},
			)
		item_group_join = (
			f"INNER JOIN ({permitted_ig_query}) permitted_ig "
			"ON permitted_ig.name = COALESCE(NULLIF(item.item_group, ''), soi.item_group)"
		)

	stock_join = ""
	if shortage_only:
		if warehouse:
			stock_join = (
				"LEFT JOIN `tabBin` bin_stock "
				"ON bin_stock.item_code = soi.item_code "
				"AND bin_stock.warehouse = %(warehouse)s"
			)
		else:
			stock_join = """
				LEFT JOIN (
					SELECT
						b.item_code,
						w.company,
						COALESCE(SUM(b.actual_qty), 0) AS actual_qty
					FROM `tabBin` b
					LEFT JOIN `tabWarehouse` w ON w.name = b.warehouse
					GROUP BY b.item_code, w.company
				) bin_stock
					ON bin_stock.item_code = soi.item_code
					AND bin_stock.company = so.company
			"""

	permitted_so_query = _build_permitted_sales_order_query(company=company, customer=customer)
	where_clause, params = _build_item_conditions(
		only_pending=only_pending,
		search=search,
		item_code=item_code,
		item_name=item_name,
		from_today=only_from_today,
		older_orders=only_older_orders,
		shortage_only=shortage_only,
	)
	if shortage_only and warehouse:
		params["warehouse"] = warehouse

	base_from = f"""
		FROM ({permitted_so_query}) permitted_so
		INNER JOIN `tabSales Order` so ON so.name = permitted_so.name
		INNER JOIN `tabSales Order Item` soi
			ON soi.parent = so.name
			AND soi.parenttype = 'Sales Order'
			AND soi.parentfield = 'items'
		LEFT JOIN `tabItem` item ON item.name = soi.item_code
		{item_group_join}
		{stock_join}
		{where_clause}
	"""
	return frappe._dict(
		page_num=page_num,
		size=size,
		offset=offset,
		warehouse=warehouse,
		empty_result=False,
		base_from=base_from,
		params=params,
	)


def _build_permitted_item_group_query(item_group=""):
	filters = {}
	if item_group:
		bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
		if not bounds:
			return None
		filters["lft"] = [">=", bounds.lft]
		filters["rgt"] = ["<=", bounds.rgt]

	query = frappe.get_list(
		"Item Group",
		fields=["name"],
		filters=filters,
		order_by=None,
		limit_page_length=0,
		distinct=True,
		run=False,
	)
	return str(query).strip().rstrip(";")


def _build_pagination(page_num, size, total_count):
	if total_count <= 0:
		total_pages = 0
	elif size <= 0:
		total_pages = 1
	else:
		total_pages = math.ceil(total_count / size)
	return {
		"page": page_num,
		"page_size": size,
		"total_count": total_count,
		"total_pages": total_pages,
		"has_next": page_num < total_pages,
		"has_prev": page_num > 1,
	}


def _escape_like(value):
	return (
		value[:140]
		.replace("\\", "\\\\")
		.replace("%", "\\%")
		.replace("_", "\\_")
	)


def _clean_text(value):
	return str(value).strip() if value is not None else ""


def _parse_bool_flag(value, default=False):
	if value is None or (isinstance(value, str) and not value.strip()):
		return default
	return bool(sbool(value))


def _build_permitted_sales_order_query(company="", customer=""):
	filters = {
		"docstatus": 1,
		"status": ["!=", CLOSED_SALES_ORDER_STATUS],
	}
	if company:
		filters["company"] = company
	if customer:
		filters["customer"] = customer

	query = frappe.get_list(
		"Sales Order",
		fields=["name"],
		filters=filters,
		order_by=None,
		limit_page_length=0,
		distinct=True,
		run=False,
	)
	return str(query).strip().rstrip(";")


def _build_item_conditions(
	only_pending=False,
	search="",
	item_code="",
	item_name="",
	from_today=False,
	older_orders=False,
	shortage_only=False,
):
	conditions = ["COALESCE(soi.item_code, '') != ''"]
	params = {}

	if only_pending:
		conditions.append("COALESCE(soi.qty, 0) > COALESCE(soi.delivered_qty, 0)")

	if shortage_only:
		conditions.append(
			"COALESCE(bin_stock.actual_qty, 0) < "
			"(GREATEST(COALESCE(soi.qty, 0) - COALESCE(soi.delivered_qty, 0), 0) "
			"* COALESCE(NULLIF(soi.conversion_factor, 0), 1))"
		)

	if from_today or older_orders:
		params["today_date"] = str(getdate())
		if from_today:
			conditions.append("COALESCE(soi.delivery_date, so.delivery_date) >= %(today_date)s")
		if older_orders:
			conditions.append("COALESCE(soi.delivery_date, so.delivery_date) < %(today_date)s")

	if item_code:
		conditions.append("soi.item_code = %(item_code)s")
		params["item_code"] = item_code

	if item_name:
		conditions.append(
			"COALESCE(NULLIF(item.item_name, ''), NULLIF(soi.item_name, ''), soi.item_code) LIKE %(item_name)s"
		)
		params["item_name"] = f"%{_escape_like(item_name)}%"

	if search:
		conditions.append(
			"("
			"so.name LIKE %(search)s "
			"OR so.customer LIKE %(search)s "
			"OR COALESCE(so.customer_name, '') LIKE %(search)s "
			"OR soi.item_code LIKE %(search)s "
			"OR COALESCE(soi.item_name, '') LIKE %(search)s"
			")"
		)
		params["search"] = f"%{_escape_like(search)}%"

	return "WHERE " + " AND ".join(conditions), params


def _fetch_bin_quantities(rows, warehouse=""):
	item_codes = list({row.item_code for row in rows if row.get("item_code")})
	if not item_codes:
		return {}

	if warehouse:
		bin_rows = frappe.db.sql(
			"""
			SELECT
				item_code,
				COALESCE(actual_qty, 0) AS actual_qty,
				COALESCE(projected_qty, 0) AS projected_qty
			FROM `tabBin`
			WHERE item_code IN %(item_codes)s
				AND warehouse = %(warehouse)s
			""",
			{"item_codes": tuple(item_codes), "warehouse": warehouse},
			as_dict=True,
		)
		return {
			row.item_code: (flt(row.actual_qty), flt(row.projected_qty))
			for row in bin_rows
		}

	bin_rows = frappe.db.sql(
		"""
		SELECT
			b.item_code,
			w.company,
			COALESCE(SUM(b.actual_qty), 0) AS actual_qty,
			COALESCE(SUM(b.projected_qty), 0) AS projected_qty
		FROM `tabBin` b
		LEFT JOIN `tabWarehouse` w ON w.name = b.warehouse
		WHERE b.item_code IN %(item_codes)s
		GROUP BY b.item_code, w.company
		""",
		{"item_codes": tuple(item_codes)},
		as_dict=True,
	)
	return {
		(row.item_code, row.company): (flt(row.actual_qty), flt(row.projected_qty))
		for row in bin_rows
	}


def _lookup_bin_stock(row, stock_map, warehouse=""):
	if warehouse:
		return stock_map.get(row.item_code, (0.0, 0.0))
	return stock_map.get(
		(row.item_code, row.company),
		stock_map.get((row.item_code, None), (0.0, 0.0)),
	)


def _serialize_row(row, stock_map, warehouse=""):
	conversion_factor = flt(row.conversion_factor) or 1.0
	so_requested_qty = flt(row.so_requested_qty)
	so_delivered_qty = flt(row.so_delivered_qty)
	so_pending_qty = max(so_requested_qty - so_delivered_qty, 0.0)
	available_qty, projected_qty = _lookup_bin_stock(row, stock_map, warehouse=warehouse)

	return {
		"sales_order": row.sales_order,
		"sales_order_item": row.sales_order_item,
		"transaction_date": _format_date(row.transaction_date),
		"delivery_date": _format_date(row.delivery_date),
		"status": row.status,
		"company": row.company,
		"customer": row.customer,
		"customer_name": row.customer_name,
		"item_code": row.item_code,
		"item_name": row.item_name,
		"uom": row.uom,
		"stock_uom": row.stock_uom,
		"conversion_factor": conversion_factor,
		"warehouse": row.warehouse,
		"requested_qty": flt(so_requested_qty * conversion_factor),
		"delivered_qty": flt(so_delivered_qty * conversion_factor),
		"pending_qty": flt(so_pending_qty * conversion_factor),
		"available_qty": flt(available_qty),
		"projected_qty": flt(projected_qty),
		"so_requested_qty": so_requested_qty,
		"so_delivered_qty": so_delivered_qty,
		"so_pending_qty": so_pending_qty,
	}


def _serialize_grouped_row(row, stock_map, warehouse=""):
	available_qty, projected_qty = _lookup_bin_stock(row, stock_map, warehouse=warehouse)
	has_single_uom = bool(row.get("uom"))

	return {
		"transaction_date": _format_date(row.transaction_date),
		"delivery_date": _format_date(row.delivery_date),
		"company": row.company,
		"item_code": row.item_code,
		"item_name": row.item_name,
		"order_count": cint(row.order_count),
		"uom": row.uom if has_single_uom else None,
		"stock_uom": row.stock_uom,
		"conversion_factor": flt(row.conversion_factor) if has_single_uom else None,
		"requested_qty": flt(row.requested_qty),
		"delivered_qty": flt(row.delivered_qty),
		"pending_qty": flt(row.pending_qty),
		"available_qty": flt(available_qty),
		"projected_qty": flt(projected_qty),
		"so_requested_qty": flt(row.so_requested_qty) if has_single_uom else None,
		"so_delivered_qty": flt(row.so_delivered_qty) if has_single_uom else None,
		"so_pending_qty": flt(row.so_pending_qty) if has_single_uom else None,
	}


def _serialize_v2_row(row):
	conversion_factor = flt(row.conversion_factor) or 1.0
	so_requested_qty = flt(row.so_requested_qty)
	so_delivered_qty = flt(row.so_delivered_qty)
	so_pending_qty = max(so_requested_qty - so_delivered_qty, 0.0)
	pending_qty = flt(row.pending_qty)
	available_qty = flt(row.available_qty)
	remaining_stock_qty = max(available_qty - (flt(row.cum_pending_qty) - pending_qty), 0.0)
	allocated_qty = min(pending_qty, remaining_stock_qty)
	shortfall_qty = max(pending_qty - allocated_qty, 0.0)

	return {
		"sales_order": row.sales_order,
		"sales_order_item": row.sales_order_item,
		"transaction_date": _format_date(row.transaction_date),
		"delivery_date": _format_date(row.delivery_date),
		"status": row.status,
		"company": row.company,
		"customer": row.customer,
		"customer_name": row.customer_name,
		"item_code": row.item_code,
		"item_name": row.item_name,
		"uom": row.uom,
		"stock_uom": row.stock_uom,
		"conversion_factor": conversion_factor,
		"warehouse": row.warehouse,
		"requested_qty": flt(so_requested_qty * conversion_factor),
		"delivered_qty": flt(so_delivered_qty * conversion_factor),
		"pending_qty": pending_qty,
		"available_qty": available_qty,
		"projected_qty": flt(row.projected_qty),
		"allocated_qty": flt(allocated_qty),
		"remaining_stock_qty": flt(remaining_stock_qty),
		"shortfall_qty": flt(shortfall_qty),
		"total_item_pending_qty": flt(row.total_item_pending_qty),
		"stock_status": "pending" if shortfall_qty > 0 else "completed",
		"so_requested_qty": so_requested_qty,
		"so_delivered_qty": so_delivered_qty,
		"so_pending_qty": so_pending_qty,
	}


def _normalize_stock_status(value):
	normalized = _clean_text(value).lower() or "pending"
	aliases = {
		"pending": "pending",
		"shortage": "pending",
		"completed": "completed",
		"covered": "completed",
		"all": "all",
	}
	if normalized not in aliases:
		frappe.throw(_("Invalid stock_status. Expected pending, completed, or all."))
	return aliases[normalized]


def _fetch_sales_order_items_v2(
	page=1,
	page_size=DEFAULT_PAGE_SIZE,
	company=None,
	pending_only=1,
	from_today=0,
	stock_status="pending",
	search=None,
	customer=None,
	item_code=None,
	item_name=None,
	item_group=None,
	warehouse=None,
	include_item_group_scope=False,
):
	if not frappe.has_permission("Sales Order", "read"):
		frappe.throw(_("You do not have permission to read Sales Orders."), frappe.PermissionError)

	page_num = max(cint(page), 1)
	size = min(max(cint(page_size) or DEFAULT_PAGE_SIZE, 1), MAX_PAGE_SIZE)
	offset = (page_num - 1) * size

	company = _clean_text(company)
	search = _clean_text(search)
	customer = _clean_text(customer)
	item_code = _clean_text(item_code)
	item_name = _clean_text(item_name)
	item_group = _clean_text(item_group)
	warehouse = _clean_text(warehouse)
	only_pending = _parse_bool_flag(pending_only, default=True)
	is_from_today = _parse_bool_flag(from_today, default=False)
	normalized_status = _normalize_stock_status(stock_status)

	outer_group_join = ""
	if include_item_group_scope:
		if not frappe.has_permission("Item Group", "read"):
			frappe.throw(_("You do not have permission to read Item Groups."), frappe.PermissionError)
		permitted_ig_query = _build_permitted_item_group_query(item_group=item_group)
		if permitted_ig_query is None:
			return {
				"data": [],
				"pagination": _build_pagination(page_num, size, 0),
			}
		outer_group_join = (
			f"INNER JOIN ({permitted_ig_query}) permitted_ig "
			"ON permitted_ig.name = t.resolved_item_group"
		)

	permitted_so_query = _build_permitted_sales_order_query(company=company)
	today_date = str(getdate())
	params = {"today_date": today_date}

	if warehouse:
		stock_join = (
			"LEFT JOIN `tabBin` bin_stock "
			"ON bin_stock.item_code = soi.item_code "
			"AND bin_stock.warehouse = %(warehouse)s"
		)
		params["warehouse"] = warehouse
	else:
		stock_join = """
			LEFT JOIN (
				SELECT
					b.item_code,
					w.company,
					COALESCE(SUM(b.actual_qty), 0) AS actual_qty,
					COALESCE(SUM(b.projected_qty), 0) AS projected_qty
				FROM `tabBin` b
				LEFT JOIN `tabWarehouse` w ON w.name = b.warehouse
				GROUP BY b.item_code, w.company
			) bin_stock
				ON bin_stock.item_code = soi.item_code
				AND bin_stock.company = so.company
		"""

	inner_conditions = ["COALESCE(soi.item_code, '') != ''"]
	if only_pending:
		inner_conditions.append("COALESCE(soi.qty, 0) > COALESCE(soi.delivered_qty, 0)")
	if is_from_today:
		inner_conditions.append("COALESCE(soi.delivery_date, so.delivery_date) >= %(today_date)s")
		alloc_order_sql = """
			COALESCE(soi.delivery_date, so.delivery_date) IS NULL ASC,
			COALESCE(soi.delivery_date, so.delivery_date) ASC,
			so.creation ASC,
			so.name ASC,
			soi.idx ASC,
			soi.name ASC
		"""
	else:
		# Priority B: today first, then older (< today), then future (> today).
		alloc_order_sql = """
			CASE
				WHEN COALESCE(soi.delivery_date, so.delivery_date) = %(today_date)s THEN 0
				WHEN COALESCE(soi.delivery_date, so.delivery_date) < %(today_date)s THEN 1
				WHEN COALESCE(soi.delivery_date, so.delivery_date) > %(today_date)s THEN 2
				ELSE 3
			END ASC,
			COALESCE(soi.delivery_date, so.delivery_date) ASC,
			so.creation ASC,
			so.name ASC,
			soi.idx ASC,
			soi.name ASC
		"""

	factor_expr = "COALESCE(NULLIF(soi.conversion_factor, 0), 1)"
	pending_expr = f"(GREATEST(COALESCE(soi.qty, 0) - COALESCE(soi.delivered_qty, 0), 0) * {factor_expr})"
	remaining_before_expr = "GREATEST(t.available_qty - (t.cum_pending_qty - t.pending_qty), 0)"

	outer_conditions = []
	if is_from_today:
		outer_conditions.append("t.delivery_date >= %(today_date)s")
	else:
		outer_conditions.append("t.delivery_date < %(today_date)s")

	if normalized_status == "pending":
		outer_conditions.append(f"{remaining_before_expr} < t.pending_qty")
	elif normalized_status == "completed":
		outer_conditions.append(f"{remaining_before_expr} >= t.pending_qty")

	if customer:
		outer_conditions.append("t.customer = %(customer)s")
		params["customer"] = customer
	if item_code:
		outer_conditions.append("t.item_code = %(item_code)s")
		params["item_code"] = item_code
	if item_name:
		outer_conditions.append("t.item_name LIKE %(item_name)s")
		params["item_name"] = f"%{_escape_like(item_name)}%"
	if search:
		outer_conditions.append(
			"("
			"t.sales_order LIKE %(search)s "
			"OR t.customer LIKE %(search)s "
			"OR COALESCE(t.customer_name, '') LIKE %(search)s "
			"OR t.item_code LIKE %(search)s "
			"OR COALESCE(t.item_name, '') LIKE %(search)s"
			")"
		)
		params["search"] = f"%{_escape_like(search)}%"

	outer_where = "WHERE " + " AND ".join(outer_conditions) if outer_conditions else ""
	allocated_subquery = f"""
		SELECT
			so.name AS sales_order,
			soi.name AS sales_order_item,
			so.creation AS so_creation,
			soi.idx AS soi_idx,
			so.transaction_date,
			COALESCE(soi.delivery_date, so.delivery_date) AS delivery_date,
			so.status,
			so.company,
			so.customer,
			COALESCE(NULLIF(so.customer_name, ''), so.customer) AS customer_name,
			soi.item_code,
			COALESCE(NULLIF(item.item_name, ''), NULLIF(soi.item_name, ''), soi.item_code) AS item_name,
			COALESCE(NULLIF(item.item_group, ''), soi.item_group) AS resolved_item_group,
			soi.uom,
			COALESCE(NULLIF(soi.stock_uom, ''), soi.uom) AS stock_uom,
			{factor_expr} AS conversion_factor,
			COALESCE(NULLIF(soi.warehouse, ''), so.set_warehouse, '') AS warehouse,
			COALESCE(soi.qty, 0) AS so_requested_qty,
			COALESCE(soi.delivered_qty, 0) AS so_delivered_qty,
			{pending_expr} AS pending_qty,
			COALESCE(bin_stock.actual_qty, 0) AS available_qty,
			COALESCE(bin_stock.projected_qty, 0) AS projected_qty,
			SUM({pending_expr}) OVER (
				PARTITION BY soi.item_code, so.company
				ORDER BY {alloc_order_sql}
			) AS cum_pending_qty,
			SUM({pending_expr}) OVER (
				PARTITION BY soi.item_code, so.company
			) AS total_item_pending_qty
		FROM ({permitted_so_query}) permitted_so
		INNER JOIN `tabSales Order` so ON so.name = permitted_so.name
		INNER JOIN `tabSales Order Item` soi
			ON soi.parent = so.name
			AND soi.parenttype = 'Sales Order'
			AND soi.parentfield = 'items'
		LEFT JOIN `tabItem` item ON item.name = soi.item_code
		{stock_join}
		WHERE {" AND ".join(inner_conditions)}
	"""

	base_from = f"""
		FROM ({allocated_subquery}) t
		{outer_group_join}
		{outer_where}
	"""

	total_count = cint(frappe.db.sql(f"SELECT COUNT(*) {base_from}", params)[0][0])
	pagination = _build_pagination(page_num, size, total_count)

	rows = []
	if total_count > 0 and offset < total_count:
		raw_rows = frappe.db.sql(
			f"""
			SELECT t.*
			{base_from}
			ORDER BY
				t.delivery_date IS NULL ASC,
				t.delivery_date ASC,
				t.so_creation ASC,
				t.sales_order ASC,
				t.soi_idx ASC,
				t.sales_order_item ASC
			LIMIT %(limit)s OFFSET %(offset)s
			""",
			{**params, "limit": size, "offset": offset},
			as_dict=True,
		)
		rows = [_serialize_v2_row(row) for row in raw_rows]

	return {
		"data": rows,
		"pagination": pagination,
	}


def _format_date(value):
	if not value:
		return None
	return str(getdate(value))
