const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
let calls = [];
let fail = false;
let loading = 0;
const messages = [];
const context = vm.createContext({
  frappe: {
    dom: {
      freeze(message) { assert.equal(message, 'Loading…'); loading++; },
      unfreeze() { loading--; assert.ok(loading >= 0); },
    },
    session: { user: 'Administrator' },
    ui: { form: { on() {} } },
    utils: { scroll_to() {} },
    after_ajax: (callback) => callback(),
    msgprint: (message) => messages.push(message),
    call: async (args) => { calls.push(args); if (fail) throw new Error('Validation failed'); },
  },
  __: (value) => value,
  flt: (value) => Number(value || 0),
  setTimeout, clearTimeout,
});
vm.runInContext(fs.readFileSync(path.resolve(__dirname, '../../public/js/sales_order.js'), 'utf8'), context);
function form() {
  const fields = ['item_code', 'qty', 'rate', 'uom', 'conversion_factor', 'delivery_date'];
  const grid = {
    docfields: fields.map((fieldname) => ({ fieldname, read_only: 0, allow_on_submit: 0 })),
    refresh() {},
    update_docfield_property(name, property, value) {
      this.docfields.find((field) => field.fieldname === name)[property] = value;
    },
  };
  return {
    doc: { name: 'SO-1', docstatus: 1, brand_filter: 'OLD', modified: 'timestamp',
      items: [{name: 'row-1', item_code: 'ITEM-1', qty: 1, rate: 20}] },
    fields_dict: { brand_filter: {df: {read_only: 0, allow_on_submit: 0}},
      items: {df: {read_only: 0, allow_on_submit: 0}, grid} },
    buttons: {}, reloads: 0,
    save() { throw new Error('Native save must not be used'); },
    set_df_property(name, property, value) { this.fields_dict[name].df[property] = value; },
    refresh_field() {},
    add_custom_button(name, action) { this.buttons[name] = action; },
    remove_custom_button(name) { delete this.buttons[name]; },
    page: { set_primary_action(name, action) { this.action = action; } },
    async reload_doc() { this.reloads++; },
  };
}
async function run() {
  const frm = form();
  const originalSave = frm.save;
  context.setup_sales_order_inline_edit(frm);
  frm.buttons['Edit Order']();
  assert.equal(frm.buttons['Save Changes'], undefined, 'Save should only appear as the primary action');
  assert.equal(typeof frm.buttons['Cancel'], 'function');
  assert.equal(frm.fields_dict.brand_filter.df.allow_on_submit, 1);
  assert.equal(frm.fields_dict.items.df.allow_on_submit, 1);
  assert.ok(frm.fields_dict.items.grid.docfields.every((field) => field.allow_on_submit === 1));
  frm.doc.brand_filter = 'NEW';
  frm.doc.items[0].item_code = 'ITEM-2';
  frm.doc.items.push({name: 'new-row', item_code: 'ITEM-3', qty: 3, rate: 50});
  await frm.save();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].args.brand, 'NEW');
  assert.equal(calls[0].args.modified, 'timestamp');
  assert.equal(calls[0].args.items[0].docname, 'row-1');
  assert.equal(calls[0].args.items[1].docname, null);
  assert.equal(frm.save, originalSave);
  assert.equal(frm.fields_dict.items.df.allow_on_submit, 0);
  assert.equal(frm.reloads, 1);
  assert.equal(frm.doc.docstatus, 1);
  assert.equal(loading, 0, 'Save must clear the loader');

  const cancelled = form();
  context.start_sales_order_inline_edit(cancelled);
  await cancelled.buttons['Cancel']();
  assert.equal(calls.length, 1, 'Cancel must not write');
  assert.equal(cancelled.reloads, 1);
  assert.equal(cancelled.__srv_inline_edit, undefined);

  const invalid = form();
  context.start_sales_order_inline_edit(invalid);
  fail = true;
  await invalid.save();
  assert.equal(messages.length, 1, 'Failed requests must show a useful message without an unhandled rejection');
  assert.match(messages[0].message, /edits are still available/);
  assert.ok(invalid.__srv_inline_edit, 'Failed save must keep edits available');
  assert.equal(invalid.__srv_inline_edit.saving, false);
  assert.equal(invalid.reloads, 0);
  assert.equal(loading, 0, 'Failed save must clear the loader');

  context.frappe.call = async () => { throw {responseJSON: {_server_messages: '["Validation failed"]'}}; };
  await invalid.save();
  assert.equal(messages.length, 1, 'Do not duplicate structured errors already displayed by Frappe');

  context.frappe.call = async () => {
    throw {status: 500, responseText: '<!doctype html><script>server error</script>'};
  };
  await invalid.save();
  assert.equal(messages.length, 2);
  assert.ok(!messages[1].message.includes('<'), 'Never render the HTML error response');
  assert.equal(invalid.doc.items[0].item_code, 'ITEM-1');
  assert.equal(invalid.__srv_inline_edit.saving, false);
  assert.equal(loading, 0);

  context.frappe.call = async () => {};
  await invalid.save();
  assert.equal(invalid.reloads, 1, 'A failed save must allow a successful retry');
  assert.equal(invalid.__srv_inline_edit, undefined);

  let completeRequest;
  let requestCount = 0;
  context.frappe.call = () => {
    requestCount++;
    return new Promise((resolve) => { completeRequest = resolve; });
  };
  const doubleSave = form();
  context.start_sales_order_inline_edit(doubleSave);
  const firstSave = doubleSave.save();
  await Promise.resolve();
  await doubleSave.save();
  assert.equal(requestCount, 1, 'Repeated Save clicks must not send duplicate requests');
  completeRequest();
  await firstSave;
  assert.equal(doubleSave.reloads, 1);
  assert.equal(loading, 0);

  context.frappe.call = async () => {};
  const reloadFailed = form();
  reloadFailed.reload_doc = async () => { throw new Error('Reload failed'); };
  context.start_sales_order_inline_edit(reloadFailed);
  await reloadFailed.save();
  assert.equal(reloadFailed.__srv_inline_edit, undefined, 'A saved update must leave edit mode');
  assert.match(messages[2].message, /update was saved/);
  assert.equal(loading, 0);

  let release;
  const slow = form();
  slow.reload_doc = () => new Promise((resolve) => { release = resolve; });
  const nativeSave = () => slow.reload_doc();
  slow.save = nativeSave;
  context.setup_sales_order_loading(slow);
  const pending = slow.save('Update');
  assert.ok(loading > 0, 'Update and reload must display the loader while pending');
  release();
  await pending;
  assert.equal(loading, 0, 'Nested save and reload must clear the loader');

  const broken = form();
  broken.reload_doc = async () => { throw new Error('Reload failed'); };
  context.setup_sales_order_loading(broken);
  await assert.rejects(broken.reload_doc(), /Reload failed/);
  assert.equal(loading, 0, 'Failed reload must clear the loader');

  const stopped = form();
  // Frappe can stop on client validation without settling the Save promise.
  stopped.save = () => new Promise(() => {});
  const stoppedSave = stopped.save;
  context.setup_sales_order_loading(stopped);
  assert.equal(stopped.save, stoppedSave, 'Leave native Save and its request loader intact');
  stopped.save('Save');
  assert.equal(loading, 0, 'An unsettled validation-stopped Save must not freeze the page');

  context.frappe.session.user = 'sales@example.com';
  const ordinary = form();
  context.setup_sales_order_inline_edit(ordinary);
  assert.equal(ordinary.buttons['Edit Order'], undefined);
  context.frappe.user_roles = ['edit approved order'];
  const roleEditor = form();
  context.setup_sales_order_inline_edit(roleEditor);
  assert.equal(typeof roleEditor.buttons['Edit Order'], 'function');
  roleEditor.buttons['Edit Order']();
  assert.equal(roleEditor.fields_dict.items.df.allow_on_submit, 1);
  const draft = form();
  draft.doc.docstatus = 0;
  context.setup_sales_order_inline_edit(draft);
  assert.equal(draft.buttons['Edit Order'], undefined);
  console.log('PASS: inline editing, Save, Cancel, replacement mapping, failure recovery and access');
}
run().catch((error) => { console.error(error); process.exitCode = 1; });
