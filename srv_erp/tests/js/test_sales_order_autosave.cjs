const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
let events, itemEvents, timer, dirtyHandler, inputHandler, resolveRequest, rejectRequest, request;
const alerts = [];
let outsideUpdates = 0;
let updateListeners = [() => { outsideUpdates++; }];
const socket = {
 listeners(event) { assert.equal(event, "doc_update"); return updateListeners.slice(); },
 off(event, fn) { updateListeners = updateListeners.filter((value) => value !== fn); },
 on(event, fn) { updateListeners.push(fn); },
};
let fullRefreshes = 0, toolbarUpdates = 0, navigations = 0, renames = 0, replacedURL, syncCalls = 0;
const frm = {
 doc: { doctype: "Sales Order", name: "new-sales-order-1", docstatus: 0, __unsaved: 1,
 items: [{ doctype: "Sales Order Item", name: "new-item-1", item_code: "ITEM", qty: 1, __islocal: 1, parentfield: "items", parenttype: "Sales Order", parent: "new-sales-order-1" }], customer: "Customer", modified: "old", creation: "" },
 docname: "new-sales-order-1", in_form: true,
 rename_notify(doctype, oldName, name) {
  renames++;
  assert.equal(oldName, this.docname);
  this.docname = name;
  if (this.in_form) navigations++;
 },
 perm: [{ create: 1, write: 1 }], wrapper: {},
 is_new: () => false, is_dirty: () => Boolean(frm.doc.__unsaved),
 script_manager: { trigger: async () => {} }, refresh: async () => { fullRefreshes++; },
 toolbar: { set_title() { toolbarUpdates++; }, show_title_as_dirty() {}, set_primary_action() {} },
};
const qtyEditor = { doc: frm.doc.items[0], docname: "new-item-1", input: "1.000" };
const expandedQtyEditor = { doc: frm.doc.items[0], docname: "new-item-1" };
const gridRow = { doc: frm.doc.items[0], on_grid_fields_dict: { qty: qtyEditor },
 grid_form: { fields_dict: { qty: expandedQtyEditor } },
};
frm.fields_dict = {
 customer: { doc: frm.doc, docname: frm.doc.name },
 items: { df: { fieldname: "items" }, grid: {
  grid_rows: [gridRow], grid_rows_by_docname: { "new-item-1": gridRow },
 } },
};
const context = {
 window: { cur_frm: frm, history: {
  state: {}, replaceState(state, title, url) { replacedURL = url; },
 } }, __: (text, args) => args ? text.replace("{0}", args[0]) : text,
 console: { error() {} },
 setTimeout: (fn) => { timer = fn; }, clearTimeout() {},
 $: (target) => ({ off() { return this; }, on(event, selector, fn) {
  if (event === "dirty.srv_autosave") dirtyHandler = selector;
  if (event === "input.srv_autosave") inputHandler = fn;
 }, trigger(event) { if (target.commit) target.commit(event); } }),
 frappe: {
  ui: { form: { on: (doctype, handlers) => {
   if (doctype === "Sales Order") events = handlers;
   else { assert.equal(doctype, "Sales Order Item"); itemEvents = handlers; }
  } } },
  request: { ajax_count: 0 }, realtime: { socket },
  router: { current_route: ["Form", "Sales Order", "new-sales-order-1"],
   make_url: (parts) => "/app/" + parts.map(encodeURIComponent).join("/"),
  },
  route_history: [["Form", "Sales Order", "new-sales-order-1"]],
  call: (opts) => { request = opts; return new Promise((resolve, reject) => { resolveRequest = resolve; rejectRequest = reject; }); },
  show_alert: (alert) => alerts.push(alert),
  get_doc: () => frm.doc,
  model: {
   get_all_docs: (doc) => [doc],
   has_value: (doctype, name, field) => Boolean(frm.doc[field]),
   sync: (result) => {
    syncCalls++;
    const saved = result.docs[0];
    if (saved.localname) frm.rename_notify("Sales Order", saved.localname, saved.name);
    if (frm.doc.name === saved.name) {
     // Native sync updates existing child objects in place when row IDs change.
     const rows = saved.items.map((row) => {
      const old = frm.doc.items.find((d) => d.name === row.name || d.name === row.localname);
      if (!old) return row;
      for (const key of Object.keys(old)) if (!(key in row)) delete old[key];
      return Object.assign(old, row);
     });
     for (const key of Object.keys(frm.doc)) if (!(key in saved)) delete frm.doc[key];
     Object.assign(frm.doc, saved, { items: rows });
    } else frm.doc = structuredClone(saved);
   },
  },
  meta: { get_docfield_copy: () => ({ customer: { fieldname: "customer", reqd: 1 } }) },
 },
};
vm.runInNewContext(fs.readFileSync(`${__dirname}/../../public/js/sales_order_autosave.js`, "utf8"), context);
const tick = () => new Promise(setImmediate);
(async () => {
 events.onload(frm);
 dirtyHandler(); timer(); await tick();
 assert.equal(request.freeze, false);
 assert.ok(request.args.origin);
 for (const listener of updateListeners) listener({ doctype: "Sales Order", name: frm.doc.name, srv_autosave_origin: request.args.origin });
 assert.equal(outsideUpdates, 0, "Own autosave echo must not trigger Refresh or reload");
 for (const listener of updateListeners) listener({ doctype: "Sales Order", name: frm.doc.name, srv_autosave_origin: "another-tab" });
 assert.equal(outsideUpdates, 1, "Keep conflict handling for another tab/user");
 for (const listener of updateListeners) listener({ doctype: "Sales Order", name: frm.doc.name });
 assert.equal(outsideUpdates, 2, "Keep ordinary external updates");
 for (const listener of updateListeners) listener({ doctype: "Sales Invoice", srv_autosave_origin: request.args.origin });
 assert.equal(outsideUpdates, 3, "Leave other doctypes unchanged");
 assert.equal(request.silent, true, "Autosave must not open server message dialogs");
 assert.equal(JSON.parse(request.args.doc).docstatus, 0);
 const saved = JSON.parse(request.args.doc);
 saved.modified = "new"; saved.creation = "server-created"; saved.localname = saved.name; saved.name = "SO-1"; delete saved.__unsaved;
 saved.items[0].localname = saved.items[0].name;
 saved.items[0].name = "ROW-1";
 saved.items[0].parent = saved.name;
 saved.items[0].creation = "server-row-created";
 delete saved.items[0].__islocal;
 frm.doc.customer = "Edited during request";
 frm.doc.items[0].qty = 7;
 qtyEditor.input = "9"; // Newer typing not yet committed by blur/change.
 const firstRequest = request;
 dirtyHandler(); timer(); await tick();
 assert.equal(request, firstRequest, "Queue changes instead of overlapping save requests");
 resolveRequest({ message: { docs: [saved] } }); await tick();
 assert.equal(syncCalls, 1, "Apply only the merged document, never the stale qty=1 response");
 assert.equal(frm.doc.items[0].qty, 7, "Keep quantity changed during autosave");
 assert.equal(qtyEditor.docname, "ROW-1", "Rebind the active quantity editor to the saved row");
 assert.equal(expandedQtyEditor.docname, "ROW-1", "Rebind the expanded row editor too");
 assert.equal(qtyEditor.doc, frm.doc.items[0]);
 assert.equal(qtyEditor.input, "9", "Never replace typing that has not blurred yet");
 assert.equal(frm.fields_dict.customer.docname, "SO-1", "Rebind header fields after first autosave");
 assert.equal(frm.fields_dict.items.grid.grid_rows_by_docname["ROW-1"], gridRow);
 assert.equal(frm.fields_dict.items.grid.grid_rows_by_docname["new-item-1"], undefined);
 // Simulate the editor committing on blur through its new docname.
 const target = frm.doc.items.find((row) => row.name === qtyEditor.docname);
 assert.ok(target, "Quantity changes must target an existing saved row");
 target.qty = Number(qtyEditor.input);
 assert.equal(navigations, 0, "First autosave must not route or rebuild the form");
 assert.equal(renames, 1, "Keep native rename bookkeeping");
 assert.equal(frm.in_form, true, "Restore form mode after syncing");
 assert.equal(replacedURL, "/app/sales-order/SO-1");
 assert.equal(context.frappe.router.current_route[2], "SO-1");
 assert.equal(context.frappe.route_history[0][2], "SO-1");
 assert.equal(frm.doc.customer, "Edited during request");
 assert.equal(frm.doc.modified, "new");
 assert.equal(frm.doc.creation, "server-created", "Use persisted Created On for the next save");
 assert.equal(frm.doc.items[0].creation, "server-row-created");
 assert.equal(frm.doc.__unsaved, 1);
 assert.equal(frm.__srv_autosaving, false);
 timer(); await tick();
 assert.equal(JSON.parse(request.args.doc).customer, "Edited during request", "Save queued edits on the next request");
 assert.equal(JSON.parse(request.args.doc).items[0].qty, 9, "Persist the latest typed quantity on the next save");
 const queued = JSON.parse(request.args.doc);
 delete queued.__unsaved; delete queued.localname;
 resolveRequest({ message: { docs: [queued] } }); await tick();
 assert.equal(fullRefreshes, 0);
 // Add a second item to an already-saved order. Native sync mutates its
 // row name in place, so the grid lookup must discard its temporary key too.
 const secondRow = { doctype: "Sales Order Item", name: "new-item-2", item_code: "ITEM-2", qty: 1,
  __islocal: 1, parentfield: "items", parenttype: "Sales Order", parent: frm.doc.name };
 frm.doc.items.push(secondRow); frm.doc.__unsaved = 1;
 const secondEditor = { doc: secondRow, docname: secondRow.name, input: "11" };
 const secondGridRow = { doc: secondRow, on_grid_fields_dict: { qty: secondEditor } };
 frm.fields_dict.items.grid.grid_rows.push(secondGridRow);
 frm.fields_dict.items.grid.grid_rows_by_docname[secondRow.name] = secondGridRow;
 dirtyHandler(); timer(); await tick();
 const secondSaved = JSON.parse(request.args.doc);
 secondSaved.items[1].localname = secondSaved.items[1].name;
 secondSaved.items[1].name = "ROW-2";
 delete secondSaved.items[1].__islocal; delete secondSaved.__unsaved;
 secondRow.qty = 11;
 const previousSyncCalls = syncCalls;
 resolveRequest({ message: { docs: [secondSaved] } }); await tick();
 assert.equal(syncCalls, previousSyncCalls + 1);
 assert.equal(frm.doc.items[1].qty, 11, "Keep a new item's quantity in an existing order");
 assert.equal(secondEditor.docname, "ROW-2");
 assert.equal(secondEditor.doc, frm.doc.items[1]);
 assert.equal(frm.fields_dict.items.grid.grid_rows_by_docname["new-item-2"], undefined);
 assert.equal(frm.fields_dict.items.grid.grid_rows_by_docname["ROW-2"], secondGridRow);
 const blank = { doctype: "Sales Order Item", name: "new-item-3", __islocal: 1,
  parentfield: "items", parenttype: "Sales Order", parent: frm.doc.name, qty: 1 };
 frm.doc.items.push(blank);
 frm.doc.workflow_state = "Pending";
 frm.doc.custom_order_sent_for_review = 1;
 itemEvents.items_add(frm); timer(); await tick();
 const completed = JSON.parse(request.args.doc);
 assert.equal(completed.items.length, 2, "Add Row saves previous completed items without the blank editor");
 assert.equal(completed.items[1].qty, 11);
 assert.equal(completed.workflow_state, "Pending");
 assert.equal(completed.custom_order_sent_for_review, 0, "Add Row must not open approval Actions");
 delete completed.__unsaved;
 const beforeBlankSync = syncCalls;
 resolveRequest({ message: { docs: [completed] } }); await tick();
 assert.equal(syncCalls, beforeBlankSync + 1);
 assert.equal(frm.doc.items.length, 3, "Keep the blank row available for typing");
 assert.equal(frm.doc.items[2].name, "new-item-3");
 assert.equal(frm.doc.items[2].__islocal, 1);
 assert.equal(frm.is_dirty(), false, "A blank placeholder must not show Not Saved after completed items save");
 assert.equal(frm.doc.items[1].qty, 11);
 frm.doc.items.pop(); // User removes the unused blank editor before later checks.
 request = null;
 frm.doc.docstatus = 1;
 dirtyHandler(); timer(); await tick();
 assert.equal(request, null, "Submitted orders retain their existing behavior");
 frm.doc.docstatus = 0; frm.doc.customer = "";
 dirtyHandler(); timer(); await tick();
 assert.equal(request, null, "Wait for mandatory fields");
 frm.doc.customer = "Customer"; frm.doc.__unsaved = 1;
 dirtyHandler(); timer(); await tick();
 rejectRequest(new Error("Example validation failure")); await tick();
 assert.equal(alerts.length, 0, "Keep background failures quiet until Submit");
 assert.ok(frm.__srv_autosave_error);
 dirtyHandler(); timer(); await tick();
 rejectRequest(new Error("Example validation failure")); await tick();
 assert.equal(alerts.length, 0, "Background saves must never show popups");
 frm.doc.customer = "New Customer";
 dirtyHandler(); timer(); await tick();
 const confirmed = JSON.parse(request.args.doc);
 delete confirmed.__unsaved;
 resolveRequest({ message: { docs: [confirmed] } }); await tick();
 assert.equal(fullRefreshes, 0, "Saving must not rebuild the form or interrupt item editors");
 assert.ok(toolbarUpdates > 0, "Update the saved document title without refreshing fields");
 // Server validation errors stay silent and retain unsaved edits until Submit.
 frm.doc.__unsaved = 1;
 frm.doc.customer = "Invalid Customer";
 dirtyHandler(); timer(); await tick();
 rejectRequest({ responseJSON: { _server_messages: JSON.stringify([
  JSON.stringify({ message: "Customer is disabled" })
 ]) } }); await tick();
 assert.equal(alerts.length, 0, "Defer server validation notices until Submit");
 assert.equal(frm.doc.__unsaved, 1);
 const typing = { dataset: { fieldtype: "Float" }, isConnected: true,
  commit(event) { assert.equal(event, "change"); frm.doc.items[0].qty = 14; frm.doc.__unsaved = 1; },
 };
 inputHandler({ target: typing }); timer(); // Commit without blurring the editor.
 assert.equal(frm.doc.items[0].qty, 14);
 timer(); await tick();
 assert.equal(JSON.parse(request.args.doc).items[0].qty, 14, "Autosave typing without waiting for blur");
 const typed = JSON.parse(request.args.doc); delete typed.__unsaved;
 resolveRequest({ message: { docs: [typed] } }); await tick();
 const previousTimer = timer;
 inputHandler({ target: { ...typing, dataset: { fieldtype: "Link" } } });
 assert.equal(timer, previousTimer, "Let Link controls validate their native selection");
 console.log("PASS: background autosave, typed grid values without blur, concurrent edits and mandatory fields");
})().catch((error) => { console.error(error); process.exitCode = 1; });

// Submit saves first; SRV submits through workflow, other brands await approval.
async function checkReviewToolbar() {
 let label, primaryLabel, primaryClick, hidden = false, request, originalCalls = 0;
 let handlers, finishAutosave, toolbarDirty, reviewNotices = 0;
 const form = {
  doc: { doctype: "Sales Order", name: "SO-2", docstatus: 0, workflow_state: "Pending",
   items: [{ item_code: "ITEM" }], customer: "Customer" },
  wrapper: {}, perm: [{ write: 1 }], is_dirty: () => Boolean(form.doc.__unsaved), is_new: () => false,
  toolbar: {}, script_manager: { trigger: async (event) => { if (event === "srv_order_review_ready") reviewNotices++; } }, refresh: async () => {},
  states: { setup_btn() { originalCalls++; primaryLabel = null; hidden = false; } },
  page: {
   actions_btn_group: { find() { return { text(value) { label = value; } }; } },
   set_primary_action(value, fn) { primaryLabel = value; primaryClick = fn; },
   hide_actions_menu() { hidden = true; },
  },
 };
 let mandatory = true, failSave = false, failWorkflow = false, loading = 0;
 const workflowCalls = [];
 const api = {
  dom: { freeze() { loading++; }, unfreeze() { loading--; } },
  validated: true, after_ajax: async () => {},
  ui: { form: { on(doctype, value) { if (doctype === "Sales Order") handlers = value; }, check_mandatory: () => mandatory } },
  call: async (options) => {
   request = options;
   if (failSave) throw new Error("Validation failed");
   const saved = JSON.parse(options.args.doc);
   delete saved.__unsaved;
   saved.custom_order_sent_for_review = 1;
   return { message: { docs: [saved] } };
  },
  xcall: async (method, args) => {
   workflowCalls.push({ method, args });
   if (failWorkflow) throw new Error('Workflow failed');
   return { ...form.doc, docstatus: 1, workflow_state: 'Approved' };
  },
  show_alert() {}, get_doc: () => form.doc,
  model: { get_all_docs: (doc) => [doc], sync: (result) => { form.doc = result.docs ? result.docs[0] : result; } },
  meta: { get_docfield_copy: () => ({}) },
 };
 vm.runInNewContext(fs.readFileSync(`${__dirname}/../../public/js/sales_order_autosave.js`, "utf8"), {
  frappe: api, window: { cur_frm: form }, __: (text) => text,
  console: { error() {} }, clearTimeout() {}, setTimeout() {},
  $: () => ({ off() { return this; }, on(event, callback) {
   if (event === "dirty.srv_autosave") toolbarDirty = callback;
  } }),
 });
 handlers.onload(form);
 assert.equal(primaryLabel, "Submit");
 assert.equal(hidden, true, "Hide approval Actions during preparation");
 assert.equal(reviewNotices, 0);
 form.__srv_autosave_promise = new Promise((resolve) => { finishAutosave = resolve; });
 const pending = primaryClick();
 await tick();
 assert.equal(request, undefined, "Wait for background save before final validation");
 form.doc.customer = "Latest Customer";
 finishAutosave(); await pending;
 assert.equal(request.args.send_for_review, 1);
 assert.equal(request.freeze, false, "The handoff owns the loader across save and workflow");
 assert.equal(loading, 0);
 assert.equal(JSON.parse(request.args.doc).customer, "Latest Customer");
 assert.equal(form.doc.docstatus, 0, "Submit never approves or ERP-submits the order");
 assert.equal(form.doc.workflow_state, "Pending");
 assert.equal(reviewNotices, 1, "Display approval guidance after successful explicit Submit");
 form.states.setup_btn(true);
 assert.equal(label, "Actions");
 assert.equal(primaryLabel, null);
 assert.equal(hidden, false, "Keep native workflow options after Submit");
 // The persisted flag must retain Actions on reopening the order.
 handlers.refresh(form);
 form.states.setup_btn(true);
 assert.equal(hidden, false);
 form.doc.__unsaved = 1;
 toolbarDirty();
 assert.equal(form.doc.custom_order_sent_for_review, 0, "Editing returns a previously handed-off order to preparation");
 assert.equal(primaryLabel, "Submit", "Keep Submit in Save's original position after editing");
 assert.equal(hidden, true, "Do not show Actions for unsent edits");
 delete form.doc.__unsaved;
 delete form.doc.custom_order_sent_for_review;
 form.states.setup_btn(true);
 mandatory = false; request = undefined;
 await primaryClick();
 assert.equal(request, undefined, "Incomplete orders remain in preparation");
 assert.equal(form.doc.custom_order_sent_for_review, undefined);
 mandatory = true; failSave = true;
 await primaryClick();
 assert.equal(form.doc.custom_order_sent_for_review, undefined, "Failed save must not expose approval Actions");
 assert.equal(reviewNotices, 1, "Failed Submit must not show a successful review handoff");
 assert.equal(workflowCalls.length, 0, 'Other brands must retain Administrator approval');

 // SRV Submit must execute the actual workflow after persisting the latest edits.
 form.doc.brand_filter = 'SRV';
 form.doc.custom_order_sent_for_review = 0;
 form.states.setup_btn(true);
 await primaryClick();
 assert.equal(workflowCalls.length, 0, 'Failed draft validation must never submit');
 assert.equal(loading, 0);
 failSave = false;
 failWorkflow = true;
 await assert.rejects(primaryClick(), /Workflow failed/);
 assert.equal(form.doc.docstatus, 0, 'Failed workflow keeps the draft');
 assert.equal(form.__srv_sending_for_review, false);
 assert.equal(form.selected_workflow_action, null);
 assert.equal(loading, 0, 'Workflow errors must release the loader');
 failWorkflow = false;
 await primaryClick();
 assert.equal(workflowCalls.at(-1).method, 'frappe.model.workflow.apply_workflow');
 assert.equal(workflowCalls.at(-1).args.action, 'Submit');
 assert.equal(form.doc.docstatus, 1, 'SRV Submit must submit the Sales Order');
 assert.equal(form.doc.workflow_state, 'Approved');
 assert.equal(loading, 0);
 form.doc.docstatus = 1;
 form.states.setup_btn(true);
 assert.equal(hidden, false, "Approved orders retain native workflow actions");
 console.log("PASS: SRV Submit applies workflow, other brands retain review, validation failures and loaders handled");
}
checkReviewToolbar().catch((error) => { console.error(error); process.exitCode = 1; });

// Approval notices belong to the explicit Submit handoff, not draft refreshes.
{
 const notices = [];
 const noticeContext = vm.createContext({
  frappe: { ui: { form: { on() {} } }, boot: {}, session: { user: "Administrator" } },
  __: (text, args) => args ? text.replace("{0}", args[0]) : text, cint: Number,
 });
 vm.runInContext(fs.readFileSync(`${__dirname}/../../public/js/sales_order.js`, "utf8"), noticeContext);
 const draft = {
  doc: { docstatus: 0, workflow_state: "Pending", brand_filter: "Other", items: [
   { item_code: "NEW-ITEM", custom_item_requires_approval: 1 },
  ] },
  page: { set_indicator() {} },
  dashboard: { set_headline_alert: (message) => notices.push(message) },
 };
 noticeContext.refresh_sales_order_item_approval_indicator(draft);
 assert.equal(notices.length, 0, "Do not display approval notices while composing");
 draft.doc.custom_order_sent_for_review = 1;
 noticeContext.refresh_sales_order_item_approval_indicator(draft);
 assert.equal(notices.length, 1);
 assert.match(notices[0], /Waiting for approval.*NEW-ITEM/);
 console.log("PASS: approval banner appears after explicit Submit only");
}
