// Copyright (c) 2026, Nishant Bhickta and contributors
// For license information, please see license.txt

frappe.query_reports["Item Cost Analysis"] = {
	"filters": [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
		},
		{
			fieldname: "item_code",
			label: __("Item"),
			fieldtype: "Link",
			options: "Item",
		},
		{
			fieldname: "item_group",
			label: __("Item Group"),
			fieldtype: "Link",
			options: "Item Group",
		},
		{
			fieldname: "brand",
			label: __("Brand"),
			fieldtype: "Link",
			options: "Brand",
		},
		{
			fieldname: "source_document_type",
			label: __("Voucher Type"),
			fieldtype: "Select",
			options: "\nStock Entry\nPurchase Receipt\nStock Reconciliation",
		},
		{
			fieldname: "source_status",
			label: __("Source Status"),
			fieldtype: "Select",
			options: "Active\nCancelled\nAll",
			default: "Active",
		},
	]
};
