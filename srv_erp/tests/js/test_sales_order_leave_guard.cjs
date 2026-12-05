const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");

function create_test_context({ isNew = true, dirty = true, permission = true } = {}) {
	const events = {};
	const dialogs = [];
	const calls = [];
	let hooks;
	let routes = 0;
	let saves = 0;
	let reloads = 0;
	const location = {
		href: "http://test/app/sales-order/new-test",
		reload() {
			reloads++;
		},
	};
	const button = {
		prop() {
			return this;
		},
	};
	const frm = {
		doctype: "Sales Order",
		doc: { name: "new-test", docstatus: 0, __unsaved: dirty },
		is_new: () => isNew,
		is_dirty: () => !!frm.doc.__unsaved,
		save: async () => {
			saves++;
			isNew = false;
			frm.doc.__unsaved = 0;
		},
		reload_doc: async () => {
			reloads++;
		},
	};
	const window = {
		cur_frm: frm,
		location,
		history: {
			replaceState(s, t, url) {
				location.href = url;
			},
		},
		addEventListener: (name, fn) => (events[name] = fn),
		removeEventListener() {},
	};
	const frappe = {
		router: {
			route: async () => {
				routes++;
			},
			is_app_route: (p) => p.startsWith("/app"),
		},
		ui: {
			form: { on: (dt, handlers) => (hooks = handlers) },
			Dialog: class {
				constructor(options) {
					Object.assign(this, options);
					dialogs.push(this);
				}
				show() {}
				hide() {
					this.onhide();
				}
				get_primary_btn() {
					return button;
				}
				get_secondary_btn() {
					return button;
				}
			},
		},
		model: {
			can_delete: () => permission,
			delete_from_locals: (dt, name) => {
				delete locals[dt][name];
			},
		},
		after_ajax: async () => {},
		call: async (options) => calls.push(options),
		throw: (message) => {
			throw Error(message);
		},
	};
	const locals = { "Sales Order": { "new-test": frm.doc } };
	vm.runInNewContext(
		fs.readFileSync(`${__dirname}/../../public/js/sales_order_leave_guard.js`, "utf8"),
		{
			window,
			frappe,
			locals,
			document: { activeElement: { blur() {} }, addEventListener() {} },
			URL,
			__: (s) => s,
			console: { error() {} },
		}
	);
	hooks.refresh(frm);
	return {
		frappe,
		frm,
		window,
		events,
		dialogs,
		calls,
		counts: () => ({ routes, saves, reloads }),
		leave() {
			location.href = "http://test/app/customer";
			return frappe.router.route();
		},
	};
}
const tick = () => new Promise((resolve) => setImmediate(resolve));
test("Dismiss stays on the order; explicit save permits navigation", async () => {
	const context = create_test_context();
	let leaving = context.leave();
	await tick();
	assert.equal(context.counts().routes, 0);
	assert.equal(context.window.location.href, "http://test/app/sales-order/new-test");
	context.dialogs[0].hide();
	await leaving;
	assert.equal(context.counts().routes, 0, "Closing dialog stays on order");
	leaving = context.leave();
	await tick();
	await context.dialogs[1].primary_action();
	await leaving;
	assert.equal(context.counts().saves, 1);
	assert.equal(context.counts().routes, 1);
	assert.equal(context.calls.length, 0);
});

test("Discard a new order without deleting on the server", async () => {
	const context = create_test_context();
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	await leaving;
	assert.equal(context.calls.length, 0, "New order discarded without server deletion");
	assert.equal(context.counts().routes, 1);
});

test("Delete a saved draft before leaving", async () => {
	const context = create_test_context({ isNew: false });
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	await leaving;
	assert.equal(context.calls[0].method, "frappe.client.delete");
	assert.equal(context.counts().routes, 1);
});

test("Keep the order open when deletion permission is denied", async () => {
	const context = create_test_context({ isNew: false, permission: false });
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	assert.equal(context.calls.length, 0);
	assert.equal(context.counts().routes, 0);
	context.dialogs[0].hide();
	await leaving;
});

test("Keep the order open when save validation fails", async () => {
	const context = create_test_context();
	context.frm.save = async () => {};
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].primary_action();
	assert.equal(context.counts().routes, 0, "Invalid save keeps order open");
	context.dialogs[0].hide();
	await leaving;
});

test("Navigate directly from a clean saved order", async () => {
	const context = create_test_context({ isNew: false, dirty: false });
	await context.leave();
	assert.equal(context.dialogs.length, 0);
	assert.equal(context.counts().routes, 1);
});

test("Ask before refreshing with F5", async () => {
	const context = create_test_context();
	let prevented = false;
	const refreshing = context.events.keydown({
		key: "F5",
		preventDefault() {
			prevented = true;
		},
		stopImmediatePropagation() {},
	});
	await tick();
	assert.equal(prevented, true);
	assert.equal(context.counts().reloads, 0);
	await context.dialogs[0].secondary_action();
	await refreshing;
	assert.equal(context.counts().reloads, 1);
});

test("Warn before unloading an unsaved order", async () => {
	const context = create_test_context();
	let prevented = false;
	const unload = {
		preventDefault() {
			prevented = true;
		},
	};
	context.events.beforeunload(unload);
	assert.equal(prevented, true);
	assert.equal(unload.returnValue, "");
});
