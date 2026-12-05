import frappe


def get_sales_order_uom(item_group, group_cache=None):
    group_cache = {} if group_cache is None else group_cache
    hierarchy = []

    while item_group:
        hierarchy.append(item_group)

        if item_group not in group_cache:
            group_cache[item_group] = frappe.db.get_value(
                "Item Group", item_group,
                ["parent_item_group", "custom_sales_order_uom"],
            ) or (None, None)
        item_group = group_cache[item_group][0]

    for group_name in reversed(hierarchy):
        sales_order_uom = group_cache[group_name][1]

        if sales_order_uom:
            return sales_order_uom, group_name

    return None, None


def validate_sales_order_uom(doc, method=None):
    item_groups = {}
    allowed_uoms = {}
    group_cache = {}
    for row in doc.items:
        if not row.item_code:
            continue

        if row.item_code not in item_groups:
            item_groups[row.item_code] = frappe.db.get_value(
                "Item", row.item_code, "item_group",
            )
        item_group = item_groups[row.item_code]

        if not item_group:
            continue

        if item_group not in allowed_uoms:
            allowed_uoms[item_group] = get_sales_order_uom(item_group, group_cache)
        allowed_uom, group_name = allowed_uoms[item_group]

        if not allowed_uom:
            continue

        if row.uom != allowed_uom:
            frappe.throw(
                f"Item <b>{row.item_code}</b> belongs to "
                f"Item Group <b>{group_name}</b>. "
                f"The allowed Sales Order UOM is "
                f"<b>{allowed_uom}</b>."
            )
