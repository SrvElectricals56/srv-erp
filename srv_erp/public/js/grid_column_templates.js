/* global srv_erp */
import Grid from "frappe/public/js/frappe/form/grid";
import GridRow from "frappe/public/js/frappe/form/grid_row";

frappe.provide("srv_erp.grid_columns");

srv_erp.grid_columns.get_boot_config = function () {
	return frappe.boot.srv_erp_grid_columns || { can_publish: false, templates: {} };
};

srv_erp.grid_columns.get_template = function (parent_doctype, child_doctype) {
	const templates = srv_erp.grid_columns.get_boot_config().templates || {};
	return templates[parent_doctype]?.[child_doctype] || null;
};

const standard_setup_user_defined_columns =
	Grid.prototype.setup_user_defined_columns;

Grid.prototype.setup_user_defined_columns = function () {
	if (!this.frm) {
		return standard_setup_user_defined_columns.apply(this, arguments);
	}

	const parent_doctype = this.frm.doctype;
	const grid_settings = frappe.get_user_settings(parent_doctype, "GridView");
	const template = srv_erp.grid_columns.get_template(parent_doctype, this.doctype);
	if (grid_settings[this.doctype]?.length || !template?.length) {
		return standard_setup_user_defined_columns.apply(this, arguments);
	}

	// Give Frappe's synchronous setup the shared default without saving it as a preference.
	const user_settings = frappe.model.user_settings;
	const saved_settings = user_settings[parent_doctype];
	user_settings[parent_doctype] = {
		...saved_settings,
		GridView: { ...grid_settings, [this.doctype]: template },
	};
	try {
		return standard_setup_user_defined_columns.apply(this, arguments);
	} finally {
		if (saved_settings === undefined) {
			delete user_settings[parent_doctype];
		} else {
			user_settings[parent_doctype] = saved_settings;
		}
	}
};

const standard_configure_columns =
	GridRow.prototype.configure_dialog_for_columns_selector;

GridRow.prototype.configure_dialog_for_columns_selector = function () {
	standard_configure_columns.apply(this, arguments);

	if (!this.frm || !srv_erp.grid_columns.get_boot_config().can_publish) {
		return;
	}

	this.grid_settings_dialog.add_custom_action(__("Publish Shared Default"), () => {
		this.validate_columns_width();
		if (!this.selected_columns_for_grid?.length) {
			frappe.throw(__("Select at least one grid column."));
		}

		frappe.confirm(
			__("Use these {0} columns as the default for users without a custom layout?", [__(this.grid.doctype)]),
			() => {
				frappe.call({
					method: "srv_erp.grid_column_templates.publish_grid_columns",
					args: {
						parent_doctype: this.frm.doctype,
						child_doctype: this.grid.doctype,
						columns: this.selected_columns_for_grid,
					},
					freeze: true,
					freeze_message: __("Publishing grid columns..."),
					callback: (response) => {
						const published = response.message;
						const config = srv_erp.grid_columns.get_boot_config();
						config.templates[published.parent_doctype] ||= {};
						config.templates[published.parent_doctype][published.child_doctype] =
							published.columns;
						this.grid.visible_columns = [];
						this.grid.reset_grid();
						this.grid_settings_dialog.hide();
						frappe.show_alert({
							message: __("Shared grid default published."),
							indicator: "green",
						});
					},
				});
			}
		);
	});
};
