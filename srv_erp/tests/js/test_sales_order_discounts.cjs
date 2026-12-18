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
assert.match(salesOrderScript, /"input\.srvOrderDiscount"/);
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
rows.sale = { rate: 100, srv_sale_discount_percentage: 10 };
context.apply_rate_discount({}, "Sales Order Item", "sale");
assert.equal(rows.sale.rate, 90, "Item Sale Discount must reduce rate before totaling");
assert.equal(rows.sale.srv_rate_before_discount, 100);
assert.equal(rows.sale.srv_last_sale_discount_percentage, 10);
rows.sale.__applying_srv_rate_discount = false;
context.apply_rate_discount({}, "Sales Order Item", "sale");
assert.equal(rows.sale.rate, 90, "Sale Discount must not compound on recalculation");
rows.sale.srv_sale_discount_percentage = 0;
context.apply_rate_discount({}, "Sales Order Item", "sale");
assert.equal(rows.sale.rate, 100, "Clearing Sale Discount must restore original rate");

rows.table = { rate: 200, srv_discount_percentage: 0, srv_sale_discount_percentage: 0 };
const tableForm = {
  doc: {
    custom_discount__as_per_list: 0,
    srv_total_discount_percentage: 0,
    additional_discount_percentage: 0,
    apply_discount_on: "",
    discount_amount: 0,
    srv_discounts: [
      { discount_percentage: 10 },
      { discount_percentage: 10 },
    ],
    items: [{ doctype: "Sales Order Item", name: "table" }],
  },
  refresh_field() {},
};
assert.equal(context.get_order_discount_percentage(tableForm), 19);
context.sync_order_discount_table(tableForm);
assert.equal(tableForm.doc.custom_discount__as_per_list, 19);
assert.equal(tableForm.doc.srv_total_discount_percentage, 19);
assert.equal(tableForm.doc.additional_discount_percentage, 19);
assert.equal(tableForm.doc.apply_discount_on, "Grand Total");
context.apply_rate_discount({}, "Sales Order Item", "table");
assert.equal(rows.table.rate, 200, "Order discount must not change the item rate");
const cascadingTenTen = context.get_order_discount_amounts(
  {
    doc: {
      grand_total: 81,
      rounded_total: 81,
      discount_amount: 19,
      additional_discount_percentage: 19,
      apply_discount_on: "Grand Total",
      items: [],
    },
  },
  19
);
assert.equal(cascadingTenTen.amount_before_discount, 100);
assert.equal(cascadingTenTen.discount_amount, 19);
assert.equal(cascadingTenTen.amount_after_discount, 81);
tableForm.doc.srv_discounts = [
  { discount_percentage: 10 },
  { discount_percentage: 5 },
];
assert.equal(context.get_order_discount_percentage(tableForm), 14.5);
tableForm.doc.srv_discounts = [
  { discount_percentage: 60 },
  { discount_percentage: 50 },
];
assert.equal(context.get_order_discount_percentage(tableForm), 80);
assert.equal(context.validate_order_discount_rows(tableForm), true);
tableForm.doc.srv_discounts = [];
context.sync_order_discount_table(tableForm);
assert.equal(tableForm.doc.additional_discount_percentage, 0);
assert.equal(tableForm.doc.discount_amount, 0);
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
assert.equal(context.parse_order_discount_percentage("15"), 15);
assert.equal(context.parse_order_discount_percentage("15.00%"), 15);
assert.equal(context.parse_order_discount_percentage(""), 0);
assert.equal(context.parse_order_discount_percentage("not-a-number"), null);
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
