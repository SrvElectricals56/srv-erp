const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const test = require("node:test");

const groups = {
	Child: { parent_item_group: "Parent", custom_sales_order_uom: "Box" },
	Parent: { parent_item_group: "Root", custom_sales_order_uom: "Carton" },
	Root: { parent_item_group: null, custom_sales_order_uom: "PC" },
};

test("UOM lookup fetches each group once and honors the highest configured ancestor", async () => {
	const calls = [];
	const context = vm.createContext({
		frappe: {
			ui: { form: { on() {} } },
			db: { get_value: async (doctype, name, fields) => {
				calls.push({ doctype, name, fields: Array.from(fields) });
				return { message: groups[name] };
			} },
		},
	});
	vm.runInContext(fs.readFileSync(`${__dirname}/../../public/js/sales_order.js`, "utf8"), context);
	assert.equal(await context.get_sales_order_uom("Child"), "PC");
	assert.deepEqual(calls.map((call) => call.name), ["Child", "Parent", "Root"]);
	for (const call of calls) {
		assert.deepEqual(call.fields, ["parent_item_group", "custom_sales_order_uom"]);
	}
});
