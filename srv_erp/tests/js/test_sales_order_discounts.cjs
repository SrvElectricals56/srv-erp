const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const rows = {};
const context = vm.createContext({
  frappe: {
	throw(message) {
	  throw new Error(message);
	},
    ui: { form: { on() {} } },
    model: {
      set_value(dt, name, field, value) {
        Object.assign(
          rows[name],
          typeof field === "string" ? { [field]: value } : field
        );
        return Promise.resolve();
      },
    },
  },
  locals: { "Sales Order Item": rows },
  flt: (value) => Number(value) || 0,
	__: (message) => message,
  precision: () => 2,
	clearTimeout: () => {},
  setTimeout: () => {},
});
const salesOrderScript = fs.readFileSync(
  path.resolve(__dirname, "../../public/js/sales_order.js"),
  "utf8"
);
vm.runInContext(salesOrderScript, context);
assert.match(salesOrderScript, /__\("Discount Amount"\)/);
assert.match(salesOrderScript, /__\("Net Amount"\)/);
assert.match(salesOrderScript, /pb-3 mb-3 font-weight-bold/);
assert.doesNotMatch(salesOrderScript, /__\("Less: Discount"\)/);
assert.doesNotMatch(salesOrderScript, /__\("Amount After Discount"\)/);
rows.new = { rate: 0, price_list_rate: 100, srv_discount_percentage: 10 };
context.apply_rate_discount({}, "Sales Order Item", "new");
assert.equal(rows.new.rate, 0);
assert.equal(
  rows.new.srv_last_discount_percentage,
  undefined,
  "Wait for the real rate"
);
rows.new.rate = 100;
context.apply_rate_discount({}, "Sales Order Item", "new");
assert.equal(rows.new.rate, 90);
rows.new.__applying_srv_rate_discount = false;
context.apply_rate_discount({}, "Sales Order Item", "new");
assert.equal(rows.new.rate, 90, "Recalculation must not compound discounts");
rows.other = { srv_discount_percentage: 0 };
context.set_item_discount_default({ doc: {} }, "Sales Order Item", "other");
assert.equal(rows.other.srv_discount_percentage, 0);
context.set_item_discount_default(
  { doc: { custom_discount__as_per_list: 12 } },
  "Sales Order Item",
  "other"
);
assert.equal(rows.other.srv_discount_percentage, 12);
assert.equal(
  rows.new.srv_discount_percentage,
  10,
  "Another order keeps its own discount"
);
rows.table = { rate: 200, srv_discount_percentage: 0 };
const tableForm = {
  doc: {
    custom_discount__as_per_list: 0,
    srv_total_discount_percentage: 0,
    srv_discounts: [
      { discount_percentage: 10 },
      { discount_percentage: 5 },
    ],
    items: [{ doctype: "Sales Order Item", name: "table" }],
  },
  refresh_field() {},
};
assert.equal(context.get_order_discount_percentage(tableForm), 15);
context.sync_order_discount_table(tableForm);
assert.equal(tableForm.doc.custom_discount__as_per_list, 15);
assert.equal(tableForm.doc.srv_total_discount_percentage, 15);
context.apply_rate_discount({}, "Sales Order Item", "table");
assert.equal(rows.table.rate, 170, "Discount table total must update the item rate");
const amountSummary = context.get_order_discount_amounts(
  { doc: { rounded_total: 680, items: [] } },
  32
);
assert.ok(Math.abs(amountSummary.amount_before_discount - 1000) < 0.001);
assert.ok(Math.abs(amountSummary.discount_amount - 320) < 0.001);
assert.equal(amountSummary.amount_after_discount, 680);
assert.equal(context.parse_order_discount_percentage("15"), 15);
assert.equal(context.parse_order_discount_percentage("15.00%"), 15);
assert.equal(context.parse_order_discount_percentage(""), 0);
assert.equal(context.parse_order_discount_percentage("not-a-number"), 0);
const disabledRoundingSummary = context.get_order_discount_amounts(
  { doc: { disable_rounded_total: 1, rounded_total: 0, grand_total: 680, items: [] } },
  32
);
assert.equal(disabledRoundingSummary.amount_after_discount, 680);
rows.loading = {
  rate: 0,
  price_list_rate: 100,
  srv_rate_before_discount: 100,
  srv_discount_percentage: 10,
  srv_last_discount_percentage: 10,
};
context.apply_rate_discount({}, "Sales Order Item", "loading");
assert.equal(
  rows.loading.rate,
  90,
  "A temporary zero must not overwrite a known base"
);
console.log("Sales Order discount regression checks passed");
