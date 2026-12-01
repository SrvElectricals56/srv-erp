const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const handlers = {};
let callImpl = async () => ({ message: null });

const context = vm.createContext({
	frappe: {
		ui: {
			form: {
				on(doctype, map) {
					handlers[doctype] = map;
				},
			},
		},
		call(opts) {
			return callImpl(opts);
		},
	},
	locals: {},
	document: {},
	$: () => ({
		off() {
			return { on() {} };
		},
	}),
	setTimeout,
	clearTimeout,
});

vm.runInContext(
	fs.readFileSync(path.resolve(__dirname, "../../public/js/sales_order.js"), "utf8"),
	context
);

function makeFrm(doc) {
	const setCalls = [];
	return {
		doc: { ...doc },
		fields_dict: { items: { grid: { grid_rows: [] } } },
		set_query() {},
		setCalls,
		async set_value(fieldname, value) {
			this.doc[fieldname] = value;
			setCalls.push([fieldname, value]);
		},
	};
}

async function run() {
	// 1. Populates delivery_date when brand_filter changes and API returns a date
	const calls = [];
	callImpl = async (opts) => {
		calls.push(opts);
		return { message: "2026-12-23" };
	};
	const frm1 = makeFrm({ docstatus: 0, brand_filter: "Brand A" });
	await handlers["Sales Order"].brand_filter(frm1);
	assert.equal(calls.length, 1);
	assert.equal(calls[0].method, "srv_erp.selling.sales_order.get_next_brand_available_date");
	assert.equal(calls[0].args.brand, "Brand A");
	assert.equal(JSON.stringify(frm1.setCalls), JSON.stringify([["delivery_date", "2026-12-23"]]));

	// 2. Leaves existing delivery_date untouched when API returns null
	callImpl = async () => ({ message: null });
	const frm2 = makeFrm({ docstatus: 0, brand_filter: "Brand B", delivery_date: "2026-12-20" });
	await context.apply_brand_schedule_delivery_date(frm2);
	assert.equal(frm2.setCalls.length, 0);
	assert.equal(frm2.doc.delivery_date, "2026-12-20");

	// 3. Ignores submitted / non-draft orders
	let calledForSubmitted = false;
	callImpl = async () => {
		calledForSubmitted = true;
		return { message: "2026-12-23" };
	};
	const frm3 = makeFrm({ docstatus: 1, brand_filter: "Brand A", delivery_date: "2026-12-15" });
	await context.apply_brand_schedule_delivery_date(frm3);
	assert.equal(calledForSubmitted, false);
	assert.equal(frm3.doc.delivery_date, "2026-12-15");

	// 4. Ignores stale response when brand changes mid-flight
	let resolveFirst;
	const firstPromise = new Promise((resolve) => {
		resolveFirst = resolve;
	});
	callImpl = async ({ args }) => {
		if (args.brand === "Brand A") {
			return firstPromise;
		}
		return { message: "2026-12-28" };
	};
	const frm4 = makeFrm({ docstatus: 0, brand_filter: "Brand A" });
	const pendingFirst = context.apply_brand_schedule_delivery_date(frm4);
	frm4.doc.brand_filter = "Brand B";
	const pendingSecond = context.apply_brand_schedule_delivery_date(frm4);
	await pendingSecond;
	resolveFirst({ message: "2026-12-12" });
	await pendingFirst;
	assert.equal(JSON.stringify(frm4.setCalls), JSON.stringify([["delivery_date", "2026-12-28"]]));
	assert.equal(frm4.doc.delivery_date, "2026-12-28");

	console.log("Sales Order brand schedule date JS checks passed");
}

run().catch((err) => {
	console.error(err);
	process.exit(1);
});
