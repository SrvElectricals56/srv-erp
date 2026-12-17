(async () => {
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const rows = {};
const discountRows = {};
const validationMessages = [];
const context = vm.createContext({
  frappe: {
	throw(message) {
	  throw new Error(message);
	},
	msgprint(options) {
	  validationMessages.push(options);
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
  locals: {
    "Sales Order Item": rows,
    "Sales Order Discount Detail": discountRows,
  },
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
assert.doesNotMatch(salesOrderScript, /__\("Rounded Total Before Discount"\)/);
assert.doesNotMatch(salesOrderScript, /"input\.srvOrderDiscount"/);
assert.match(salesOrderScript, /discount_percentage\(frm\)\s*\{\s*return sync_order_discount_table\(frm\);/);
assert.match(salesOrderScript, /preserve_order_discount_input\(frm, input\)/);
assert.doesNotMatch(salesOrderScript, /__srv_discount_commit_timer/);
assert.doesNotMatch(
  salesOrderScript,
  /addEventListener\("keydown", grid\.__srv_discount_keydown_handler, true\)/
);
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
rows.table = { rate: 200, srv_discount_percentage: 0 };
const inputRow = { name: "discount-1", discount_percentage: 0 };
const inputForm = {
  doc: { srv_discounts: [inputRow] },
  dirty() {},
};
context.preserve_order_discount_input(inputForm, {
  value: "12.50",
  closest: () => ({ dataset: { name: "discount-1" } }),
});
assert.equal(inputRow.discount_percentage, 12.5, "Keep the typed percentage in the row model");
context.preserve_order_discount_input(inputForm, {
  value: "",
  closest: () => ({ dataset: { name: "discount-1" } }),
});
assert.equal(inputRow.discount_percentage, 12.5, "Do not replace a typed value with zero on blank input");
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
assert.equal(rows.table.rate, 200, "Order discount must not change the item rate");
const amountSummary = context.get_order_discount_amounts(
  { doc: { grand_total: 1000, rounded_total: 1000, items: [] } },
  32
);
assert.equal(amountSummary.amount_before_discount, 1000);
assert.equal(amountSummary.discount_amount, 320);
assert.equal(amountSummary.amount_after_discount, 680);
const noDiscountSummary = context.get_order_discount_amounts(
  { doc: { grand_total: 1000 } },
  0
);
assert.equal(noDiscountSummary.discount_amount, 0);
assert.equal(noDiscountSummary.amount_after_discount, 1000);
const fullDiscountSummary = context.get_order_discount_amounts(
  { doc: { grand_total: 1000 } },
  100
);
assert.equal(fullDiscountSummary.discount_amount, 1000);
assert.equal(fullDiscountSummary.amount_after_discount, 0);
assert.equal(context.validate_order_discount_percentage(0), true);
assert.equal(context.validate_order_discount_percentage(100), true);
assert.equal(context.validate_order_discount_percentage(100.01), false);
assert.equal(context.validate_order_discount_percentage(-0.01), false);
discountRows.invalid = {
  name: "invalid",
  discount_percentage: 101,
};
const invalidForm = {
  doc: {
    custom_discount__as_per_list: 20,
    srv_total_discount_percentage: 20,
    srv_discounts: [discountRows.invalid],
  },
  fields_dict: {},
  dirty() {},
  refresh_field() {},
};
context.sync_order_discount_table(
  invalidForm,
  "Sales Order Discount Detail",
  "invalid"
);
assert.equal(
  discountRows.invalid.discount_percentage,
  101,
  "Invalid input must remain visible for correction instead of resetting to zero"
);
assert.equal(validationMessages.length, 1);
discountRows.invalid.discount_percentage = 150;
context.sync_order_discount_table(
  invalidForm,
  "Sales Order Discount Detail",
  "invalid"
);
assert.equal(discountRows.invalid.discount_percentage, 150);
assert.equal(validationMessages.length, 1, "Rapid duplicate errors must be suppressed");
const disabledRoundingSummary = context.get_order_discount_amounts(
  { doc: { disable_rounded_total: 1, rounded_total: 0, grand_total: 1000, items: [] } },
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
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
