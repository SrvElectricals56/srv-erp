app_name = "srv_erp"
app_title = "Srv Erp"
app_publisher = "Nishant Bhickta"
app_description = "Custom frappe application for SRV Electricals."
app_email = "nishantbhickta@gmail.com"
app_license = "mit"

# Company policy contributed to the reusable Express Tally Integration framework.
tally_integration_flows = [
	"srv_erp.integrations.tally_flow.SRVSalesDocumentsToTally",
]

# Apps
# ------------------

required_apps = ["erpnext", "express_tally"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "srv_erp",
# 		"logo": "/assets/srv_erp/logo.png",
# 		"title": "Srv Erp",
# 		"route": "/srv_erp",
# 		"has_permission": "srv_erp.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
	"/assets/srv_erp/css/srv_erp.css",
	"/assets/srv_erp/css/salesperson_home.css?v=20261204-2",
]
app_include_js = [
	"erp_shortcuts.bundle.js",
	"/assets/srv_erp/js/home_dashboard.js?v=20261207-1",
	"/assets/srv_erp/js/home_collections.js?v=20261121-4",
	"/assets/srv_erp/js/salesperson_home.js?v=20261204-5",
	"/assets/srv_erp/js/sales_person_defaults.js",
	"/assets/srv_erp/js/customer_quick_entry.js?v=20261127-customer-personal-dates-2",
	"/assets/srv_erp/js/dynamic_item_request.js",
	"grid_overrides.bundle.js",
	"/assets/srv_erp/js/smart_dsr_search.js?v=20261130-role-access-1",
	"/assets/srv_erp/js/overdues_cache.js?v=23",
	"/assets/srv_erp/js/uom_permissions.js",
]

boot_session = [
	"srv_erp.home_dashboard.add_access_to_boot",
	"srv_erp.smart_dsr.access.add_access_to_boot",
	"srv_erp.overdues_permissions.add_access_to_boot",
	"srv_erp.smart_dsr.home.boot_session",
	"srv_erp.smart_dsr.admin_permissions.add_admin_access_to_boot",
	"srv_erp.grid_column_templates.add_grid_column_templates_to_boot",
	"srv_erp.masters.dynamic_item.configuration.add_brand_variant_sync_to_boot",
	"srv_erp.selling.sales_order_item_approval.add_sales_order_item_approval_to_boot",
]

# include js, css files in header of web template
# web_include_css = "/assets/srv_erp/css/srv_erp.css"
# web_include_js = "/assets/srv_erp/js/srv_erp.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "srv_erp/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {
	"smart-dsr": "srv_erp/page/smart_dsr/smart_dsr.js",
	"package-barcode-generator": "srv_erp/page/package_barcode_generator/package_barcode_generator.js",
	"zero-stock-reconciliation": "srv_erp/page/zero_stock_reconciliation/zero_stock_reconciliation.js",
	"variant-builder": "srv_erp/masters/page/variant_builder/variant_builder.js",
}

# include js in doctype views
doctype_js = {
	"Customer": "public/js/customer.js",
	"Item": [
		"public/js/item.js",
		"public/js/item/variant_select_all_dialog.js",
		"public/js/item_uom_conversion.js",
	],
	"Item Attribute": "public/js/item_attribute_variant_sync.js",
	"Brand": ["public/js/item_attribute_variant_sync.js", "public/js/brand_variant_rules.js"],
	"Item Price": "public/js/item_price.js",
	"Item Expense": "public/js/item_expense.js",
		"Sales Order": [
		"public/js/sales_order.js",
		"public/js/sales_order_autosave.js",
		"public/smart_dsr/sales_order_return.js",
	],
	"Purchase Receipt": [
		"public/js/package_barcode/namespace.js",
		"public/js/package_barcode/stock_table_display.js",
		"public/js/package_barcode/scan_review.js",
		"public/js/package_barcode/quantity_control.js",
		"public/js/package_barcode/stock_scanner.js",
		"public/js/package_barcode_stock.js",
	],
	"Stock Entry": [
		"public/js/package_barcode/namespace.js",
		"public/js/package_barcode/stock_table_display.js",
		"public/js/package_barcode/scan_review.js",
		"public/js/package_barcode/quantity_control.js",
		"public/js/package_barcode/stock_scanner.js",
		"public/js/package_barcode_stock.js",
		"public/js/stock_entry_price_list.js",
	],
	"Delivery Note": [
		"public/js/package_barcode/namespace.js",
		"public/js/package_barcode/stock_table_display.js",
		"public/js/package_barcode/scan_review.js",
		"public/js/package_barcode/quantity_control.js",
		"public/js/package_barcode/stock_scanner.js",
		"public/js/package_barcode_stock.js",
		"public/js/delivery_note.js",
	],
	"Stock Reconciliation": [
		"public/js/package_barcode/namespace.js",
		"public/js/package_barcode/stock_table_display.js",
		"public/js/package_barcode/scan_review.js",
		"public/js/package_barcode/quantity_control.js",
		"public/js/package_barcode/stock_scanner.js",
		"public/js/package_barcode_stock.js",
	],
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
doctype_list_js = {
	"Package Barcode": "public/js/package_barcode_list.js",
	"Package Barcode Batch": "public/js/package_barcode_batch_list.js",
	"Brand": "public/js/item_attribute_variant_sync.js",
	"Sales Order": [
		"public/js/tree_group_list_filters.js",
		"public/js/sales_order_list.js",
	],
	"Delivery Note": [
		"public/js/tree_group_list_filters.js",
		"public/js/delivery_note_list.js",
	],
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "srv_erp/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "srv_erp.utils.jinja_methods",
# 	"filters": "srv_erp.utils.jinja_filters"
# }

# Installation
# ------------

# Deliver due occasion reminders when a new authenticated session starts.
on_session_creation = "srv_erp.user_occasions.on_session_creation"

# before_install = "srv_erp.install.before_install"
after_install = [
	"srv_erp.install.after_install",
	"srv_erp.user_email_verification.setup_email_verification",
]
before_migrate = "srv_erp.install.before_migrate"
after_migrate = ["srv_erp.install.after_migrate"]

# Uninstallation
# ------------

# before_uninstall = "srv_erp.uninstall.before_uninstall"
# after_uninstall = "srv_erp.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "srv_erp.utils.before_app_install"
# after_app_install = "srv_erp.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "srv_erp.utils.before_app_uninstall"
# after_app_uninstall = "srv_erp.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "srv_erp.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "srv_erp.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"DocShare": {"validate": "srv_erp.production.permissions.prevent_production_sharing"},
	"Customer": {
		"before_validate": [
			"srv_erp.customer.salesperson_access.assign_new_customer",
			"srv_erp.customer.customer.validate_customer_group_required",
		],
		"validate": [
			"srv_erp.customer.customer.validate_unique_gstin",
			"srv_erp.customer.customer.validate_customer_personal_dates",
		],
		"on_update": [
			"srv_erp.customer.customer.sync_customer_linked_docs",
			"srv_erp.customer.personal_date_reminders.send_reminders_on_customer_save",
		],
		"after_rename": "srv_erp.customer.customer.sync_customer_linked_docs_after_rename",
	},
	"Address": {
		"on_update": "srv_erp.customer.customer.sync_address_linked_docs",
		"after_rename": "srv_erp.customer.customer.sync_address_linked_docs",
	},
	"*": {
		"before_validate": [
			"srv_erp.selling.sales_person_user_mapping.set_mapped_sales_person",
			"srv_erp.masters.dynamic_item.guard.validate_no_unapproved_items",
		],
	},
	"Item": {
		"before_validate": "srv_erp.item.variant_uom_sync.inherit_new_variant_uoms",
		"on_trash": ["srv_erp.masters.dynamic_item.brand_rule_conflicts.delete_item_conflicts"],
		"before_insert": "srv_erp.masters.dynamic_item.guard.validate_dynamic_item_insert",
		"validate": [
			"srv_erp.item.variant_field_sync.validate_item_group_sync",
			"srv_erp.item.variant_uom_guard.validate_variant_uoms",
			"srv_erp.production.setup.validate_item_supervisor",
			"srv_erp.masters.dynamic_item.guard.protect_dynamic_item_state",
			"srv_erp.item.variant_attribute_edit.sync_variant_signature",
		],
		"on_update": [
			"srv_erp.item.variant_field_sync.sync_template_item_group_to_variants",
			"srv_erp.item.variant_uom_sync.sync_template_uoms",
			"srv_erp.item.variant_price_sync.sync_prices_to_new_variant",
		],
	},
	"Item Price": {
		"before_validate": "srv_erp.item.variant_price_sync.protect_managed_variant_price",
		"on_update": "srv_erp.item.variant_price_sync.sync_template_price_to_variants",
		"on_trash": "srv_erp.item.variant_price_sync.delete_managed_variant_prices",
	},
	"Item Attribute": {
		"validate": "srv_erp.item.variant_auto_creation.validate_item_attribute_brand_source",
		"on_update": "srv_erp.item.variant_auto_creation.handle_item_attribute_update",
	},
	"Brand": {
		"validate": [
			"srv_erp.item.variant_auto_creation.validate_brand_abbreviation",
			"srv_erp.srv_erp.doctype.brand_schedule_date.brand_schedule_date.validate_brand_schedule_dates",
		],
		"on_update": "srv_erp.item.variant_auto_creation.handle_brand_update",
		"on_trash": "srv_erp.item.variant_auto_creation.handle_brand_delete",
	},
	"Sales Order": {
		"before_validate": [
			"srv_erp.selling.sales_order_item_approval.normalize_sales_order_workflow_state",
			"srv_erp.selling.sales_order_item_approval.mark_rejected_order_for_review",
		],
		"validate": [
			"srv_erp.selling.sales_order_item_approval.validate_sales_order_item_history",
			"srv_erp.selling.sales_order_item_approval.validate_sales_order_review_request",
			"srv_erp.selling.sales_order_item_approval.validate_customer_approved_order_count",
			"srv_erp.smart_dsr.api.protect_order_visit",
			"srv_erp.selling.sales_order_discount.validate_sales_order_discounts",
			"srv_erp.selling.sales_order_uom.validate_sales_order_uom",
			# "srv_erp.selling.sales_order.validate_no_pending_sales_order",
		],
		"before_submit": [
			"srv_erp.selling.sales_order_item_approval.validate_sales_order_brand_approval",
			"srv_erp.selling.sales_order_item_approval.validate_customer_approved_order_limit",
			"srv_erp.selling.sales_order_item_approval.validate_sales_order_item_approval_submission",
		],
	},
	"Sales Person": {
		"validate": "srv_erp.selling.sales_person_user_mapping.validate_sales_person_user_mapping",
		"on_update": "srv_erp.selling.sales_person_user_mapping.sync_sales_person_user_permission",
		"on_trash": "srv_erp.selling.sales_person_user_mapping.delete_sales_person_user_permission",
	},
	"Stock Entry": {
		"validate": "srv_erp.package_barcode.service.validate_stock_transaction",
		"on_submit": "srv_erp.stock.item_expense_snapshot.capture_inward_costs",
		"on_cancel": "srv_erp.stock.item_expense_snapshot.cancel_inward_cost_snapshots",
	},
	"Purchase Receipt": {
		"validate": "srv_erp.package_barcode.service.validate_stock_transaction",
		"on_submit": "srv_erp.stock.item_expense_snapshot.capture_inward_costs",
		"on_cancel": "srv_erp.stock.item_expense_snapshot.cancel_inward_cost_snapshots",
	},
	"Delivery Note": {
		"validate": [
			# "srv_erp.selling.delivery_note.validate_delivery_sales_order_quantities",
			"srv_erp.package_barcode.service.validate_stock_transaction",
		],
		"before_validate": [
			"srv_erp.selling.delivery_note.remove_zero_quantity_items_on_submit",
			"srv_erp.selling.delivery_note.prepare_delivery_note_quantities",
			"srv_erp.selling.delivery_note.reconcile_delivery_quantities",
		],
	},
	"Stock Reconciliation": {
		"before_validate": "srv_erp.package_barcode.service.sync_stock_transaction_package_quantities",
		"validate": "srv_erp.package_barcode.service.validate_stock_transaction",
		"on_submit": "srv_erp.stock.item_expense_snapshot.capture_inward_costs",
		"on_cancel": "srv_erp.stock.item_expense_snapshot.cancel_inward_cost_snapshots",
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		"srv_erp.selling.overdue_reminders.send_overdue_reminders",
		"srv_erp.customer.personal_date_reminders.send_personal_date_reminders",
	],
	"cron": {
		"0 0 * * *": [
			"srv_erp.stock.safety_stock_alerts.check_safety_stock_levels",
		],
		"*/5 * * * *": [
			"srv_erp.smart_dsr.api.check_tracking",
			"srv_erp.smart_dsr.api.check_night_tracking",
		],
		"* * * * *": ["srv_erp.smart_dsr.meal_expenses.post_scheduled_meals"],
		"*/12 * * * *": ["srv_erp.smart_dsr.background_routes.refresh_active_routes"],
	},
}

# scheduler_events = {
# 	"all": [
# 		"srv_erp.tasks.all"
# 	],
# 	"daily": [
# 		"srv_erp.tasks.daily"
# 	],
# 	"hourly": [
# 		"srv_erp.tasks.hourly"
# 	],
# 	"weekly": [
# 		"srv_erp.tasks.weekly"
# 	],
# 	"monthly": [
# 		"srv_erp.tasks.monthly"
# 	],
# }

scheduler_events["daily"].append("srv_erp.user_occasions.send_user_occasion_reminders")

# Testing
# -------

# before_tests = "srv_erp.install.before_tests"

# Override DocType Class
# ------------------------------
# Frappe v15 does not apply extend_doctype_class, so Item Price uses a small
# subclass that only relaxes ERPNext's template-item restriction.
override_doctype_class = {
	"Sales Invoice": "srv_erp.selling.sales_invoice_controller.SRVSalesInvoice",
	"Delivery Note": "srv_erp.selling.delivery_note_controller.SRVDeliveryNote",
	"Item": "srv_erp.item.variant_attribute_edit.EditableVariantItem",
	"Item Price": "srv_erp.item.variant_price_sync.TemplateItemPrice",
	"Stock Entry": "srv_erp.stock.stock_entry.SRVStockEntry",
}

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
	"frappe.desk.doctype.notification_log.notification_log.get_notification_logs": "srv_erp.customer.personal_date_reminders.get_personal_notification_logs",
	"erpnext.controllers.item_variant.enqueue_multiple_variant_creation": "srv_erp.masters.dynamic_item.bulk_guard.enqueue_multiple_variant_creation",
	"erpnext.controllers.item_variant.create_variant_doc_for_quick_entry": "srv_erp.masters.dynamic_item.bulk_guard.create_variant_doc_for_quick_entry",
	"erpnext.selling.doctype.sales_order.sales_order.make_delivery_note": "srv_erp.selling.delivery_note.make_delivery_note",
}
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "srv_erp.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["srv_erp.utils.before_request"]
# after_request = ["srv_erp.utils.after_request"]

# Job Events
# ----------
# before_job = ["srv_erp.utils.before_job"]
# after_job = ["srv_erp.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"srv_erp.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

# Production ownership restrictions apply to lists, calendar feeds and direct documents.
permission_query_conditions = {
	"Customer": "srv_erp.customer.salesperson_access.query",
	"SRV Production Schedule": "srv_erp.production.permissions.schedule_query",
	"SRV Production Assignment": "srv_erp.production.permissions.assignment_query",
	"SRV Production Entry": "srv_erp.production.permissions.entry_query",
	"SRV Production Schedule Item": "srv_erp.production.permissions.schedule_item_query",
	"SRV Production Schedule Responsibility": "srv_erp.production.permissions.responsibility_query",
	"SRV Production Entry Item": "srv_erp.production.permissions.entry_item_query",
}
has_permission = {
	"Item": "srv_erp.item.uom_permissions.item_permission",
	"UOM": "srv_erp.item.uom_permissions.uom_permission",
	"Customer": "srv_erp.customer.salesperson_access.permission",
	"SRV Production Schedule": "srv_erp.production.permissions.schedule_permission",
	"SRV Production Assignment": "srv_erp.production.permissions.assignment_permission",
	"SRV Production Entry": "srv_erp.production.permissions.entry_permission",
}

# Smart DSR writes use service APIs; reads are always scoped to the mapped employee.
_smart_dsr_types = (
	"DSR Duty Session",
	"DSR Dealer Activity",
	"DSR Dealer Photo Evidence",
	"DSR Collection",
	"DSR Expense Record",
	"DSR Break",
	"DSR Night Stay",
	"DSR GPS Point",
	"DSR Travel Leg",
	"DSR Cash Ledger",
	"DSR Tracking Event",
	"DSR Mobile Device",
)
for _dt in _smart_dsr_types:
	permission_query_conditions[_dt] = "srv_erp.smart_dsr.security.query"
	has_permission[_dt] = "srv_erp.smart_dsr.security.permission"
permission_query_conditions["DSR"] = "srv_erp.smart_dsr.security.legacy_query"
has_permission["DSR"] = "srv_erp.smart_dsr.security.legacy_permission"
after_migrate.append("srv_erp.smart_dsr.setup.execute")
override_doctype_class["File"] = "srv_erp.smart_dsr.file.DSREvidenceFile"

# Explicit DSR control-panel roles; no roles are automatically assigned to Users.
website_route_rules = [{"from_route": "/smart-dsr/admin", "to_route": "smart-dsr-admin"}]
permission_query_conditions["DSR Admin Audit"] = "srv_erp.smart_dsr.admin_permissions.audit_query"
has_permission["DSR Admin Audit"] = "srv_erp.smart_dsr.admin_permissions.audit_permission"
doc_events["User"] = {
	event: "srv_erp.smart_dsr.admin_permissions.protect_user_access"
	for event in ("before_validate", "validate", "before_save")
}

# Scope login landing and Desk home to Sales Person users only.
after_request = ["srv_erp.smart_dsr.home.login_home"]
# Verify ownership of the email before a new User is inserted.
app_include_js.append("/assets/srv_erp/js/user_email_verification.js?v=20261203-user-audit-1")
doc_events["User"]["before_insert"] = "srv_erp.user_email_verification.validate_new_user"

after_migrate.append("srv_erp.user_email_verification.setup_email_verification")
