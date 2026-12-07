const { chromium } = require("playwright");
const path = require("path");
const assert = require("assert/strict");

const root = path.resolve(__dirname, "..");

(async () => {
	const browser = await chromium.launch({
		headless: true,
		args: ["--no-sandbox"],
	});

	const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
	const errors = [];
	page.on("pageerror", (e) => errors.push(e.message));

	await page.route("http://home-dashboard.test/**", (route) =>
		route.fulfill({ contentType: "text/html", body: "<!doctype html><html><body></body></html>" })
	);
	await page.goto("http://home-dashboard.test/");
	await page.setContent(
		'<div id="workspace" style="padding: 24px; background: #f4f5f7;"><div id="mount-host"></div></div>'
	);

	await page.evaluate(() => {
		window.__ = (s, args) => (args ? s.replace(/\{(\d+)\}/g, (_, i) => args[i]) : s);
		window.frappe = {
			boot: { home_dashboard_access: true },
			provide: (ns) => {
				const parts = ns.split(".");
				let cur = window;
				for (const part of parts) {
					cur[part] = cur[part] || {};
					cur = cur[part];
				}
			},
			datetime: {
				get_today: () => "2026-12-04",
			},
			utils: {
				escape_html: (s) =>
					String(s)
						.replace(/&/g, "&amp;")
						.replace(/</g, "&lt;")
						.replace(/>/g, "&gt;")
						.replace(/"/g, "&quot;"),
			},
			route_options: null,
			set_route: (...args) => {
				window.lastRoute = args;
				window.lastRouteOptions = window.frappe.route_options;
			},
			xcall: () => Promise.resolve(window.mockDashboardResponse),
		};

		window.mockDashboardResponse = {
			pending_sales_orders: {
				allowed: true,
				items: Array.from({ length: 12 }, (_, idx) => ({
					name: `SAL-ORD-2026-000${idx + 1}`,
					customer: `CUST-${idx + 1}`,
					customer_name: `Customer ${idx + 1} Electric Works`,
					item_count: idx + 1,
				})),
			},
			low_balance_items: {
				allowed: true,
				items: Array.from({ length: 11 }, (_, idx) => ({
					name: `SSA-000${idx + 1}`,
					item_code: `ITEM-${idx + 1}`,
					item_name: `Low Stock Item ${idx + 1}`,
					stock_uom: "Nos",
					current_stock: idx === 0 ? 0 : idx,
					safety_stock: 10,
				})),
			},
			incoming_stock: {
				allowed: true,
				items: Array.from({ length: 11 }, (_, idx) => ({
					name: `Parent Group ${idx + 1}`,
					item_group: `Parent Group ${idx + 1}`,
					stock_uom: "PC",
					actual_qty: (idx + 1) * 5,
				})),
			},
			dispatch: {
				allowed: true,
				items: Array.from({ length: 11 }, (_, idx) => ({
					name: `DN-26-000${idx + 1}`,
					customer: `CUST-${idx + 1}`,
					customer_name: `Dispatch Dealer ${idx + 1}`,
					item_count: idx + 1,
				})),
			},
		};
	});

	await page.addScriptTag({
		path: path.join(root, "srv_erp/public/js/home_dashboard.js"),
	});

	// Mount inside a ShadowRoot just like Frappe Custom HTML Block does
	await page.evaluate(async () => {
		const host = document.getElementById("mount-host");
		const shadow = host.attachShadow({ mode: "open" });
		const rootDiv = document.createElement("div");
		rootDiv.className = "srv-home-dashboard-root";
		shadow.appendChild(rootDiv);
		window.__shadowRoot = shadow;
		await window.srv_erp.home_dashboard.mount(shadow);
	});

	const metrics = await page.evaluate(() => {
		const shadow = window.__shadowRoot;
		const boxes = Array.from(shadow.querySelectorAll(".srv-home-box"));
		const box1 = boxes[0];
		const box1Body = box1.querySelector(".srv-home-box-body");
		const box1Items = Array.from(box1.querySelectorAll(".srv-home-box-item"));
		const viewAllButtons = boxes.map((b) => {
			const btn = b.querySelector(".srv-home-box-view-all");
			const headerRect = b.querySelector(".srv-home-box-header").getBoundingClientRect();
			const btnRect = btn.getBoundingClientRect();
			return {
				text: btn.textContent.trim(),
				rightAligned: btnRect.right <= headerRect.right + 1 && btnRect.left > headerRect.left,
				topAligned: btnRect.top >= headerRect.top && btnRect.bottom <= headerRect.bottom,
			};
		});

		const firstRowRects = boxes.map((b) => b.getBoundingClientRect());
		const sameRow = firstRowRects.every((r) => Math.abs(r.top - firstRowRects[0].top) < 2);

		return {
			boxCount: boxes.length,
			sameRow,
			viewAllButtons,
			box1ItemCount: box1Items.length,
			firstItemCustomer: box1Items[0].querySelector(".srv-home-box-customer").textContent.trim(),
			firstItemCount: box1Items[0].querySelector(".srv-home-box-count").textContent.trim(),
			secondItemCount: box1Items[1].querySelector(".srv-home-box-count").textContent.trim(),
			box1Scrollable:
				getComputedStyle(box1Body).overflowY === "auto" &&
				box1Body.scrollHeight > box1Body.clientHeight,
		};
	});

	assert.equal(metrics.boxCount, 4);
	assert.equal(metrics.sameRow, true);
	assert.equal(metrics.viewAllButtons.length, 4);
	for (const btn of metrics.viewAllButtons) {
		assert.equal(btn.text, "View All");
		assert.equal(btn.rightAligned, true);
		assert.equal(btn.topAligned, true);
	}
	assert.equal(metrics.box1ItemCount, 10);
	assert.equal(metrics.firstItemCustomer, "Customer 1 Electric Works");
	assert.equal(metrics.firstItemCount, "1 item");
	assert.equal(metrics.secondItemCount, "2 items");
	assert.equal(metrics.box1Scrollable, true);

	// Test clicking first item and View All button on Box 1
	await page.evaluate(() => {
		const shadow = window.__shadowRoot;
		shadow.querySelector(".srv-home-box-item").click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), [
		"Form",
		"Sales Order",
		"SAL-ORD-2026-0001",
	]);

	await page.evaluate(() => {
		const shadow = window.__shadowRoot;
		shadow.querySelector('[data-box-id="pending-sales-orders"] .srv-home-box-view-all').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), ["List", "Sales Order"]);
	assert.deepEqual(await page.evaluate(() => window.lastRouteOptions), {
		workflow_state: "Pending",
		docstatus: ["!=", 2],
		status: ["not in", ["Closed", "Cancelled", "On Hold"]],
	});

	// Box 2 (Low Balance Items) checks
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot.querySelectorAll(
					'[data-box-id="low-balance-items"] .srv-home-box-item'
				).length
		),
		10
	);
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="low-balance-items"] .srv-home-box-item').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), [
		"Form",
		"Safety Stock Alert",
		"SSA-0001",
	]);
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="low-balance-items"] .srv-home-box-view-all').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), ["List", "Safety Stock Alert"]);
	assert.deepEqual(await page.evaluate(() => window.lastRouteOptions), {
		alert_date: "2026-12-04",
		status: "Open",
	});

	// Box 3 (Daily Productions) checks
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="incoming-stock"] .srv-home-box-title')
					.textContent.trim()
		),
		"Daily Productions"
	);
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot.querySelectorAll(
					'[data-box-id="incoming-stock"] .srv-home-box-item'
				).length
		),
		10
	);
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="incoming-stock"] .srv-home-box-count')
					.textContent.trim()
		),
		"+5 PC"
	);
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="incoming-stock"] .srv-home-box-item').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), [
		"query-report",
		"Stock Ledger",
	]);
	assert.deepEqual(await page.evaluate(() => window.lastRouteOptions), {
		from_date: "2026-12-04",
		to_date: "2026-12-04",
		item_group: "Parent Group 1",
	});
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="incoming-stock"] .srv-home-box-view-all').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), ["List", "Stock Ledger Entry"]);
	assert.deepEqual(await page.evaluate(() => window.lastRouteOptions), {
		creation: [">=", "2026-12-04 00:00:00"],
		actual_qty: [">", 0],
		is_cancelled: 0,
	});

	// Box 4 (Dispatch) checks
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="dispatch"] .srv-home-box-title')
					.textContent.trim()
		),
		"Dispatch"
	);
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot.querySelectorAll(
					'[data-box-id="dispatch"] .srv-home-box-item'
				).length
		),
		10
	);
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="dispatch"] .srv-home-box-count')
					.textContent.trim()
		),
		"1 item"
	);
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="dispatch"] .srv-home-box-item').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), [
		"Form",
		"Delivery Note",
		"DN-26-0001",
	]);
	await page.evaluate(() => {
		window.__shadowRoot.querySelector('[data-box-id="dispatch"] .srv-home-box-view-all').click();
	});
	assert.deepEqual(await page.evaluate(() => window.lastRoute), ["List", "Delivery Note"]);
	assert.deepEqual(await page.evaluate(() => window.lastRouteOptions), {
		creation: [">=", "2026-12-04 00:00:00"],
		docstatus: 1,
		is_return: 0,
	});

	// Test empty state and permission-denied state
	await page.evaluate(async () => {
		window.mockDashboardResponse = {
			pending_sales_orders: { allowed: true, items: [] },
		};
		await window.srv_erp.home_dashboard.mount(window.__shadowRoot);
	});
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="pending-sales-orders"] .srv-home-box-empty')
					.textContent.trim()
		),
		"No pending sales orders."
	);

	await page.evaluate(async () => {
		window.mockDashboardResponse = {
			pending_sales_orders: { allowed: false, items: [] },
		};
		await window.srv_erp.home_dashboard.mount(window.__shadowRoot);
	});
	assert.equal(
		await page.evaluate(
			() =>
				window.__shadowRoot
					.querySelector('[data-box-id="pending-sales-orders"] .srv-home-box-empty')
					.textContent.trim()
		),
		"You do not have permission to view Sales Orders."
	);

	await page.evaluate(async () => {
		window.frappe.boot.home_dashboard_access = false;
		await window.srv_erp.home_dashboard.mount(window.__shadowRoot);
	});
	assert.equal(
		await page.evaluate(
			() => window.__shadowRoot.querySelectorAll(".srv-home-box").length
		),
		0
	);

	assert.deepEqual(errors, []);
	await browser.close();
	console.log(
		"PASS: 4 vertically scrollable boxes, View All top-right button, max 10 Pending Sales Orders with customer and item count."
	);
})().catch((e) => {
	console.error(e);
	process.exit(1);
});
