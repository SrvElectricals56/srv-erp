frappe.provide("srv_erp.home_dashboard");

(() => {
	"use strict";

	const MAX_ITEMS = 10;

	const DASHBOARD_STYLES = `
		:host {
			display: block;
		}
		.srv-home-dashboard {
			margin-bottom: 20px;
		}
		.srv-home-dashboard-grid {
			display: grid;
			grid-template-columns: repeat(4, minmax(0, 1fr));
			gap: 16px;
		}
		@media (max-width: 1199px) {
			.srv-home-dashboard-grid {
				grid-template-columns: repeat(2, minmax(0, 1fr));
			}
		}
		@media (max-width: 767px) {
			.srv-home-dashboard-grid {
				grid-template-columns: 1fr;
			}
		}
		.srv-home-box {
			display: flex;
			flex-direction: column;
			height: 300px;
			min-width: 0;
			background: var(--card-bg, #fff);
			border: 1px solid var(--border-color, #e2e8f0);
			border-radius: var(--border-radius-lg, 10px);
			overflow: hidden;
		}
		.srv-home-box-header {
			display: flex;
			align-items: center;
			justify-content: space-between;
			gap: 8px;
			padding: 12px 14px;
			border-bottom: 1px solid var(--border-color, #e2e8f0);
			flex-shrink: 0;
		}
		.srv-home-box-title {
			margin: 0;
			font-size: 14px;
			font-weight: 600;
			color: var(--heading-color, var(--text-color, #1f2937));
			white-space: nowrap;
			overflow: hidden;
			text-overflow: ellipsis;
		}
		.srv-home-box-view-all {
			flex-shrink: 0;
			padding: 3px 10px;
			font-size: 12px;
			font-weight: 500;
			line-height: 1.4;
			color: var(--text-color, #374151);
			background: var(--control-bg, #f3f4f6);
			border: 1px solid var(--border-color, #d1d5db);
			border-radius: var(--border-radius-sm, 6px);
			cursor: pointer;
			transition: background-color 0.15s ease, border-color 0.15s ease;
		}
		.srv-home-box-view-all:hover:not(:disabled) {
			background: var(--btn-default-hover-bg, #e5e7eb);
			border-color: var(--gray-400, #9ca3af);
		}
		.srv-home-box-view-all:disabled {
			opacity: 0.6;
			cursor: default;
		}
		.srv-home-box-body {
			flex: 1 1 auto;
			min-height: 0;
			overflow-y: auto;
			padding: 6px 8px;
		}
		.srv-home-box-list {
			display: flex;
			flex-direction: column;
			gap: 4px;
			margin: 0;
			padding: 0;
			list-style: none;
		}
		.srv-home-box-item {
			display: flex;
			align-items: center;
			justify-content: space-between;
			gap: 10px;
			width: 100%;
			padding: 8px 10px;
			border: 0;
			border-radius: var(--border-radius, 6px);
			background: transparent;
			color: var(--text-color, #1f2937);
			text-align: left;
			font-size: 13px;
			cursor: pointer;
			transition: background-color 0.12s ease;
		}
		.srv-home-box-item:hover {
			background: var(--control-bg, #f3f4f6);
		}
		.srv-home-box-item:focus-visible,
		.srv-home-box-view-all:focus-visible {
			outline: 2px solid var(--primary, #2490ef);
			outline-offset: 2px;
		}
		.srv-home-box-customer,
		.srv-home-box-item-label {
			flex: 1 1 auto;
			min-width: 0;
			overflow: hidden;
			text-overflow: ellipsis;
			white-space: nowrap;
			font-weight: 500;
		}
		.srv-home-box-count {
			flex-shrink: 0;
			padding: 2px 8px;
			border-radius: 999px;
			background: var(--control-bg, #f3f4f6);
			color: var(--text-muted, #6b7280);
			font-size: 12px;
			font-weight: 500;
			white-space: nowrap;
		}
		.srv-home-box-count.is-danger {
			background: #fee2e2;
			color: #b91c1c;
		}
		.srv-home-box-count.is-warning {
			background: #fef3c7;
			color: #b45309;
		}
		.srv-home-box-count.is-positive {
			background: #dcfce7;
			color: #15803d;
		}
		.srv-home-box-empty {
			display: flex;
			align-items: center;
			justify-content: center;
			height: 100%;
			padding: 16px;
			text-align: center;
			font-size: 13px;
			color: var(--text-muted, #6b7280);
		}
	`;

	const esc = (value) => frappe.utils.escape_html(String(value ?? ""));

	function formatStockQty(qty, uom) {
		const num = Number(qty || 0);
		const formatted = Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
		return uom ? `${formatted} ${uom}` : formatted;
	}

	function formatItemCount(count) {
		const n = Number(count || 0);
		return n === 1 ? __("1 item") : __("{0} items", [n]);
	}

	function getTodayDate() {
		return frappe.datetime?.get_today?.() || new Date().toISOString().slice(0, 10);
	}

	function renderLabelAndBadge(label, badgeText, labelClass = "srv-home-box-item-label", badgeTone = "") {
		const escapedLabel = esc(label);
		const toneClass = badgeTone ? ` ${badgeTone}` : "";
		return `
			<span class="${labelClass}" title="${escapedLabel}">${escapedLabel}</span>
			<span class="srv-home-box-count${toneClass}">${esc(badgeText)}</span>
		`;
	}

	function getBoxDefinitions() {
		return [
			{
				id: "pending-sales-orders",
				title: __("Pending Sales Orders"),
				dataKey: "pending_sales_orders",
				emptyMessage: __("No pending sales orders."),
				deniedMessage: __("You do not have permission to view Sales Orders."),
				onViewAll: () => {
					frappe.route_options = {
						workflow_state: "Pending",
						docstatus: ["!=", 2],
						status: ["not in", ["Closed", "Cancelled", "On Hold"]],
					};
					frappe.set_route("List", "Sales Order");
				},
				onItemClick: (item) => {
					frappe.set_route("Form", "Sales Order", item.name);
				},
				renderItemContent: (item) => {
					const customer = item.customer_name || item.customer || item.name;
					return renderLabelAndBadge(
						customer,
						formatItemCount(item.item_count),
						"srv-home-box-customer"
					);
				},
			},
			{
				id: "low-balance-items",
				title: __("Low Balance Items"),
				dataKey: "low_balance_items",
				emptyMessage: __("No low balance alerts for today."),
				deniedMessage: __("You do not have permission to view Safety Stock Alerts."),
				onViewAll: () => {
					frappe.route_options = {
						alert_date: getTodayDate(),
						status: "Open",
					};
					frappe.set_route("List", "Safety Stock Alert");
				},
				onItemClick: (item) => {
					frappe.set_route("Form", "Safety Stock Alert", item.name);
				},
				renderItemContent: (item) => {
					const label = item.item_name || item.item_code || item.name;
					const qty = Number(item.current_stock || 0);
					const badgeText = formatStockQty(qty, item.stock_uom);
					const tone = qty <= 0 ? "is-danger" : "is-warning";
					return renderLabelAndBadge(label, badgeText, "srv-home-box-item-label", tone);
				},
			},
			{
				id: "incoming-stock",
				title: __("Daily Productions"),
				dataKey: "incoming_stock",
				emptyMessage: __("No daily productions today."),
				deniedMessage: __("You do not have permission to view Stock Ledger Entries."),
				onViewAll: () => {
					frappe.route_options = {
						creation: [">=", `${getTodayDate()} 00:00:00`],
						actual_qty: [">", 0],
						is_cancelled: 0,
					};
					frappe.set_route("List", "Stock Ledger Entry");
				},
				onItemClick: (item) => {
					const today = getTodayDate();
					frappe.route_options = {
						from_date: today,
						to_date: today,
						item_group: item.item_group || item.name,
					};
					frappe.set_route("query-report", "Stock Ledger");
				},
				renderItemContent: (item) => {
					const label = item.item_group || item.item_name || item.name;
					const badgeText = `+${formatStockQty(item.actual_qty, item.stock_uom)}`;
					return renderLabelAndBadge(
						label,
						badgeText,
						"srv-home-box-item-label",
						"is-positive"
					);
				},
			},
			{
				id: "dispatch",
				title: __("Dispatch"),
				dataKey: "dispatch",
				emptyMessage: __("No dispatches today."),
				deniedMessage: __("You do not have permission to view Delivery Notes."),
				onViewAll: () => {
					frappe.route_options = {
						creation: [">=", `${getTodayDate()} 00:00:00`],
						docstatus: 1,
						is_return: 0,
					};
					frappe.set_route("List", "Delivery Note");
				},
				onItemClick: (item) => {
					frappe.set_route("Form", "Delivery Note", item.name);
				},
				renderItemContent: (item) => {
					const customer = item.customer_name || item.customer || item.name;
					return renderLabelAndBadge(
						customer,
						formatItemCount(item.item_count),
						"srv-home-box-customer"
					);
				},
			},
		];
	}

	function ensureStyles(rootElement) {
		if (!rootElement || rootElement.querySelector("style[data-srv-home-dashboard]")) {
			return;
		}
		const style = document.createElement("style");
		style.setAttribute("data-srv-home-dashboard", "1");
		style.textContent = DASHBOARD_STYLES;
		rootElement.appendChild(style);
	}

	function renderBoxMessage(bodyEl, text) {
		bodyEl.innerHTML = `<div class="srv-home-box-empty">${esc(text)}</div>`;
	}

	function renderBoxItems(bodyEl, box, payload) {
		if (payload && payload.allowed === false) {
			renderBoxMessage(bodyEl, box.deniedMessage || __("Permission required."));
			return;
		}

		const items = Array.isArray(payload?.items) ? payload.items.slice(0, MAX_ITEMS) : [];
		if (!items.length) {
			renderBoxMessage(bodyEl, box.emptyMessage);
			return;
		}

		const listEl = document.createElement("ul");
		listEl.className = "srv-home-box-list";
		items.forEach((item) => {
			const li = document.createElement("li");
			const btn = document.createElement("button");
			btn.type = "button";
			btn.className = "srv-home-box-item";
			btn.setAttribute("data-docname", item.name || "");
			btn.innerHTML = box.renderItemContent(item);
			if (typeof box.onItemClick === "function") {
				btn.addEventListener("click", () => box.onItemClick(item));
			}
			li.appendChild(btn);
			listEl.appendChild(li);
		});
		bodyEl.innerHTML = "";
		bodyEl.appendChild(listEl);
	}

	function buildBoxElement(box) {
		const card = document.createElement("section");
		card.className = "srv-home-box";
		card.setAttribute("data-box-id", box.id);

		const header = document.createElement("div");
		header.className = "srv-home-box-header";

		const title = document.createElement("h3");
		title.className = "srv-home-box-title";
		title.textContent = box.title;

		const viewAllBtn = document.createElement("button");
		viewAllBtn.type = "button";
		viewAllBtn.className = "srv-home-box-view-all";
		viewAllBtn.textContent = __("View All");
		if (typeof box.onViewAll === "function") {
			viewAllBtn.addEventListener("click", box.onViewAll);
		} else {
			viewAllBtn.disabled = true;
		}

		header.appendChild(title);
		header.appendChild(viewAllBtn);

		const body = document.createElement("div");
		body.className = "srv-home-box-body";
		if (box.placeholder) {
			renderBoxMessage(body, box.emptyMessage);
		} else {
			renderBoxMessage(body, __("Loading..."));
		}

		card.appendChild(header);
		card.appendChild(body);
		return { card, body };
	}

	srv_erp.home_dashboard.mount = async (rootElement) => {
		if (!rootElement) return;
		const container =
			rootElement.querySelector(".srv-home-dashboard-root") || rootElement;
		if (!frappe.boot?.home_dashboard_access) {
			container.innerHTML = "";
			return;
		}
		ensureStyles(rootElement);
		const mountToken = String(Date.now() + Math.random());
		container.dataset.srvMountToken = mountToken;

		const boxes = getBoxDefinitions();
		const wrapper = document.createElement("div");
		wrapper.className = "srv-home-dashboard";

		const grid = document.createElement("div");
		grid.className = "srv-home-dashboard-grid";

		const bodyByBoxId = {};
		boxes.forEach((box) => {
			const { card, body } = buildBoxElement(box);
			bodyByBoxId[box.id] = body;
			grid.appendChild(card);
		});

		wrapper.appendChild(grid);
		container.innerHTML = "";
		container.appendChild(wrapper);

		try {
			const data = await frappe.xcall("srv_erp.home_dashboard.get_home_dashboard_data");
			if (!container.isConnected || container.dataset.srvMountToken !== mountToken) {
				return;
			}
			boxes.forEach((box) => {
				if (box.placeholder || !box.dataKey) return;
				renderBoxItems(bodyByBoxId[box.id], box, data?.[box.dataKey]);
			});
		} catch (_) {
			if (!container.isConnected || container.dataset.srvMountToken !== mountToken) {
				return;
			}
			boxes.forEach((box) => {
				if (box.placeholder || !box.dataKey) return;
				renderBoxMessage(bodyByBoxId[box.id], __("Could not load data."));
			});
		}
	};
})();
