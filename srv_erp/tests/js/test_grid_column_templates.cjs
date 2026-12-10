const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = fs
	.readFileSync(path.join(__dirname, "../../public/js/grid_column_templates.js"), "utf8")
	.replace(/^import .*;$/gm, "");

function setup_grid() {
	const parent = "Sales Order";
	const child = "Sales Order Item";
	const shared = [
		{ fieldname: "item_code", columns: 2 },
		{ fieldname: "discount_percentage", columns: 1 },
	];
	const personal = [
		{ fieldname: "item_code", columns: 2 },
		{ fieldname: "item_name", columns: 3 },
	];
	const user_settings = {};
	const frappe = {
		boot: { srv_erp_grid_columns: { templates: { [parent]: { [child]: shared } } } },
		model: { user_settings },
		get_user_settings(doctype, key) {
			return user_settings[doctype]?.[key] || {};
		},
		provide() {},
	};

	class Grid {
		setup_user_defined_columns() {
			if (!this.frm) return;
			this.user_defined_columns = frappe.get_user_settings(this.frm.doctype, "GridView")[
				this.doctype
			];
		}

		reset_grid() {
			this.setup_user_defined_columns();
		}
	}

	vm.runInNewContext(source, { frappe, srv_erp: { grid_columns: {} }, Grid, GridRow: class {} });

	const grid = Object.assign(new Grid(), { frm: { doctype: parent }, doctype: child });
	return { grid, parent, child, shared, personal, user_settings };
}

test("updating Sales Order columns can add Item Name and remove Discount after a refresh", () => {
	const { grid, parent, child, shared, personal, user_settings } = setup_grid();
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, shared);

	// Frappe replaces the cached user settings with the save response before resetting the grid.
	user_settings[parent] = { GridView: { [child]: personal } };
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, personal);
	assert.deepEqual(user_settings[parent].GridView[child], personal);
});

test("the shared default is rendered without adding it to personal settings", () => {
	const { grid, parent, child, shared, user_settings } = setup_grid();
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, shared);
	assert.equal(Object.hasOwn(user_settings, parent), false);

	const saved = { GridView: { "Sales Taxes and Charges": [{ fieldname: "rate", columns: 2 }] } };
	user_settings[parent] = saved;
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, shared);
	assert.equal(user_settings[parent], saved);
	assert.equal(Object.hasOwn(saved.GridView, child), false);
});

test("resetting a personal layout returns to the shared default", () => {
	const { grid, parent, child, shared, personal, user_settings } = setup_grid();
	user_settings[parent] = { GridView: { [child]: personal } };
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, personal);

	user_settings[parent] = { GridView: null };
	grid.reset_grid();
	assert.deepEqual(grid.user_defined_columns, shared);
	assert.equal(user_settings[parent].GridView, null);
});
