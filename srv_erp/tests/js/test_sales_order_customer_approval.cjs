const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const alerts = [];
const headlines = [];
const context = vm.createContext({
  frappe: {
    session: { user: "sales@example.test" },
    ui: { form: { on() {} } },
    utils: {
      escape_html: (value) => String(value ?? ""),
    },
    show_alert(opts) {
      alerts.push(opts);
    },
  },
  cint: (value) => parseInt(value, 10) || 0,
  flt: (value) => Number(value) || 0,
  __: (message, args) => {
    if (!Array.isArray(args)) return message;
    return args.reduce(
      (text, arg, idx) => text.replace(`{${idx}}`, String(arg)),
      message
    );
  },
});

const salesOrderScript = fs.readFileSync(
  path.resolve(__dirname, "../../public/js/sales_order.js"),
  "utf8"
);
vm.runInContext(salesOrderScript, context);

function makeFrm(customer = "CUST-1", count = 1, orders = [{ name: "SAL-ORD-1" }]) {
  return {
    doc: {
      docstatus: 0,
      customer,
      customer_name: "Test Customer",
      custom_customer_approved_order_count: count,
    },
    __srv_customer_approved_status: { customer, count, orders },
    dashboard: {
      set_headline_alert(message, color) {
        headlines.push({ message, color });
      },
      clear_headline() {
        headlines.length = 0;
      },
    },
  };
}

// Case 1: Non-admin with 1 existing approved order gets Admin approval message.
context.frappe.session.user = "sales@example.test";
const nonAdminFrm = makeFrm("CUST-1", 1, []);
assert.equal(
  context.render_customer_approved_order_alert(nonAdminFrm, { toast: true }),
  true
);
assert.equal(
  headlines.at(-1).message,
  "Cannot create more than one order for customer. Admin must approve the order"
);
assert.equal(headlines.at(-1).color, "orange");

// Case 2: Admin with 1 existing approved order gets alert with clickable link button.
context.frappe.session.user = "Administrator";
const adminFrm = makeFrm("CUST-1", 1, [{ name: "SAL-ORD-2026-0001" }]);
assert.equal(
  context.render_customer_approved_order_alert(adminFrm, { toast: true }),
  true
);
assert.equal(
  context.render_customer_approved_order_alert(adminFrm, { toast: false }),
  true
);
assert.equal(headlines.length, 1, "Repeated headline updates must not duplicate warnings");
assert.match(headlines.at(-1).message, /Already Approved order exist for Test Customer/);
assert.match(headlines.at(-1).message, /href="\/app\/sales-order\/SAL-ORD-2026-0001"/);
assert.match(alerts.at(-1).message, /Already Approved order exist for Test Customer/);

// Case 3: 2 existing approved orders blocks everyone (red alert with link buttons).
const twoOrderFrm = makeFrm("CUST-1", 2, [
  { name: "SAL-ORD-1" },
  { name: "SAL-ORD-2" },
]);
assert.equal(
  context.render_customer_approved_order_alert(twoOrderFrm, { toast: true }),
  true
);
assert.equal(headlines.at(-1).color, "red");
assert.match(
  headlines.at(-1).message,
  /Cannot create more than 2 approved Sales Orders for Test Customer\./
);
assert.match(headlines.at(-1).message, /href="\/app\/sales-order\/SAL-ORD-1"/);
assert.match(headlines.at(-1).message, /href="\/app\/sales-order\/SAL-ORD-2"/);

// Case 4: 0 existing approved orders -> normal behaviour (no alert).
const cleanFrm = makeFrm("CUST-1", 0, []);
assert.equal(context.render_customer_approved_order_alert(cleanFrm, { toast: true }), false);

// Case 5: Select Brand lock based on items table (keeps field visible, never sets read_only=1).
const dfProps = {};
const inputProps = {};
const inputAttrs = {};
const linkBtnState = { disabledClass: false, pointerEvents: "" };
let awesompleteClosed = false;
const linkBtnProxy = {
  toggleClass(cls, val) {
    if (cls === "disabled") linkBtnState.disabledClass = val;
    return linkBtnProxy;
  },
  css(prop, val) {
    if (prop === "pointer-events") linkBtnState.pointerEvents = val;
    return linkBtnProxy;
  },
};
const brandLockFrm = {
  doc: { docstatus: 0, items: [{ item_code: "" }] },
  fields_dict: {
    brand_filter: {
      df: { read_only: 0 },
      $input: {
        prop(name, val) {
          inputProps[name] = val;
        },
        attr(name, val) {
          inputAttrs[name] = val;
        },
      },
      $input_area: {
        find(selector) {
          if (selector === ".link-btn") return linkBtnProxy;
          return null;
        },
      },
      awesomplete: {
        close() {
          awesompleteClosed = true;
        },
      },
    },
  },
  set_df_property(fieldname, prop, value) {
    dfProps[`${fieldname}.${prop}`] = value;
  },
};
context.toggle_sales_order_brand_filter_lock(brandLockFrm);
assert.equal(dfProps["brand_filter.read_only"], undefined, "Must not set read_only=1 on df");
assert.equal(inputProps.disabled, false, "Blank placeholder row keeps Select Brand editable");
assert.equal(linkBtnState.pointerEvents, "");

brandLockFrm.doc.items.push({ item_code: "ITEM-001" });
context.toggle_sales_order_brand_filter_lock(brandLockFrm);
assert.equal(dfProps["brand_filter.read_only"], undefined, "Must keep field visible even when empty");
assert.equal(inputProps.disabled, true, "Adding an item disables Select Brand input");
assert.equal(inputAttrs["aria-disabled"], "true");
assert.equal(linkBtnState.disabledClass, true);
assert.equal(linkBtnState.pointerEvents, "none");
assert.equal(awesompleteClosed, true);

brandLockFrm.doc.items = [{ item_code: "" }];
context.toggle_sales_order_brand_filter_lock(brandLockFrm);
assert.equal(inputProps.disabled, false, "Removing all items re-enables Select Brand input");
assert.equal(linkBtnState.disabledClass, false);
assert.equal(linkBtnState.pointerEvents, "");

console.log("Sales Order customer approved order limit JS checks passed");
