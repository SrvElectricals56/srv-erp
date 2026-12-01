const assert = require("assert/strict");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const source = fs.readFileSync(
  path.join(__dirname, "../srv_erp/public/js/smart_dsr_search.js"),
  "utf8",
);
function boot(flags) {
  const entries = new Map();
  let route;
  vm.runInNewContext(source, {
    document: {},
    $: () => ({ on: (_event, callback) => callback() }),
    frappe: {
      boot: flags,
      search: {
        utils: {
          make_function_searchable: (callback, label) =>
            entries.set(label, callback),
        },
      },
      set_route: (value) => (route = value),
    },
    window: { location: { assign: (value) => (route = value) } },
  });
  return { entries, route: () => route };
}
const salesperson = boot({
  smart_dsr_access: true,
  smart_dsr_admin_access: false,
});
assert.deepEqual([...salesperson.entries.keys()], ["Smart DSR"]);
salesperson.entries.get("Smart DSR")();
assert.equal(salesperson.route(), "smart-dsr");
const admin = boot({ smart_dsr_access: true, smart_dsr_admin_access: true });
assert.deepEqual([...admin.entries.keys()], ["Smart DSR", "Smart DSR Admin"]);
admin.entries.get("Smart DSR Admin")();
assert.equal(admin.route(), "/app/smart-dsr/admin");
assert.equal(boot({}).entries.size, 0);
console.log(
  "PASS: Smart DSR search is available only with page access; admin search stays separate.",
);
