const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");

function create_test_context({ isNew = true, dirty = true, permission = true, reloadDuringSave = false } = {}) {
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
		text() { return this; },
		prop() {
			return this;
		},
	};
	const frm = {
		doctype: "Sales Order",
		doc: { name: "new-test", docstatus: 0, __unsaved: dirty, items: [{ item_code: "ITEM-001" }] },
		is_new: () => isNew,
		is_dirty: () => !!frm.doc.__unsaved,
		save: async () => {
			saves++;
			if (reloadDuringSave) await frm.reload_doc();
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
			parse: async () => {
				const path = new URL(location.href).pathname.split("/");
				return path[2] === "sales-order"
					? ["Form", "Sales Order", decodeURIComponent(path[3])]
					: ["List", "Customer"];
			},
			route: async () => {
				routes++;
			},
			is_app_route: (p) => p.startsWith("/app"),
		},
		ui: {
			form: { on: (dt, handlers) => (hooks = handlers), check_mandatory: () => true },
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
		call: async (options) => {
			calls.push(options);
			return { message: { queued: true } };
		},
		show_alert() {},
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
			setTimeout,
			clearTimeout,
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
test("New orders without selected items leave and refresh without a prompt", async () => {
	for (const items of [undefined, [], [{}], [{ item_code: "" }]]) {
		const context = create_test_context();
		context.frm.doc.items = items;
		await context.leave();
		assert.equal(context.dialogs.length, 0);
		assert.equal(context.counts().routes, 1);
		const unexpected_prompt = () => assert.fail("Empty new order must not prompt");
		context.events.beforeunload({ preventDefault: unexpected_prompt });
		await context.events.keydown({ key: "F5", preventDefault: unexpected_prompt });
		await context.frm.reload_doc();
		assert.equal(context.dialogs.length, 0);
	}
});

test("Dirty saved orders still prompt when all items are removed", async () => {
	const context = create_test_context({ isNew: false });
	context.frm.doc.items = [];
	const leaving = context.leave();
	await tick();
	assert.equal(context.dialogs.length, 1);
	context.dialogs[0].hide();
	await leaving;
	assert.equal(context.counts().routes, 0);
});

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

test("Delete saved draft before leaving", async () => {
	const context = create_test_context({ isNew: false });
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	await leaving;
	assert.equal(context.calls[0].method, "frappe.client.delete");
	assert.equal(context.calls[0].freeze, false, "Deletion must not freeze the page");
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

test("Normal save route rename does not prompt even before dirty state clears", async () => {
	const context = create_test_context({ isNew: false, dirty: true });
	context.frm.doc.name = "SAL-ORD-0001";
	context.window.location.href = "http://test/app/sales-order/SAL-ORD-0001";
	await context.frappe.router.route();
	assert.equal(context.dialogs.length, 0);
	assert.equal(context.counts().routes, 1);
	assert.equal(context.window.location.href, "http://test/app/sales-order/SAL-ORD-0001");
});

test("Save rename proceeds while frm still holds the unsaved local document", async () => {
	const context = create_test_context();
	context.frappe.model.new_names = { "new-test": "SAL-ORD-0002" };
	context.window.location.href = "http://test/app/sales-order/SAL-ORD-0002";
	await context.frappe.router.route();
	assert.equal(context.dialogs.length, 0);
	assert.equal(context.counts().routes, 1);
});

test("Save-triggered reload does not open the leave dialog", async () => {
	const context = create_test_context({ reloadDuringSave: true });
	await context.frm.save();
	assert.equal(context.dialogs.length, 0);
	assert.equal(context.counts().reloads, 1);
	assert.equal(context.frm.__srv_save_in_progress, false);
});

test("Discard does not wait for unrelated background requests", async () => {
	const context = create_test_context();
	let ajax_waits = 0;
	context.frappe.after_ajax = async () => { ajax_waits++; };
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	await leaving;
	assert.equal(ajax_waits, 0);
	assert.equal(context.counts().routes, 1);
});

test("Only draft Sales Order saves suppress the page overlay", async () => {
	const context = create_test_context();
	for (const [doctype, action, freeze] of [
		["Sales Order", "Save", false],
		["Sales Order", "Submit", true],
		["Quotation", "Save", true],
	]) {
		await context.frappe.call({
			method: "frappe.desk.form.save.savedocs",
			args: { doc: JSON.stringify({ doctype }), action }, freeze: true,
		});
		assert.equal(context.calls.at(-1).freeze, freeze);
	}
});

test("Deletion failure keeps the draft open", async () => {
	const context = create_test_context({ isNew: false });
	context.frappe.call = async () => { throw Error("Deletion failed"); };
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].secondary_action();
	assert.equal(context.counts().routes, 0);
	assert.equal(context.frm.is_dirty(), true);
	context.dialogs[0].hide();
	await leaving;
});

test("Missing mandatory fields keep dialog usable without waiting on save", async () => {
	const context = create_test_context();
	context.frappe.ui.form.check_mandatory = () => false;
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].primary_action();
	assert.equal(context.counts().saves, 0);
	assert.equal(context.counts().routes, 0);
	context.dialogs[0].hide();
	await leaving;
});

test("Frappe validation failure releases the dialog even if save promise stays pending", async () => {
	const context = create_test_context();
	context.frm.save = (action, callback, btn, on_error) => {
		on_error();
		return new Promise(() => {});
	};
	const leaving = context.leave();
	await tick();
	await context.dialogs[0].primary_action();
	assert.equal(context.counts().routes, 0);
	context.dialogs[0].hide();
	await leaving;
});

test("A saved order made clean before dialog Save does not invoke Frappe save", async () => {
	const context = create_test_context({ isNew: false });
	const leaving = context.leave();
	await tick();
	context.frm.doc.__unsaved = 0;
	await context.dialogs[0].primary_action();
	await leaving;
	assert.equal(context.counts().saves, 0);
	assert.equal(context.counts().routes, 1);
});
