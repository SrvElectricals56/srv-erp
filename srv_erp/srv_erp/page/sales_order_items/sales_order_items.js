frappe.provide("srv_erp.sales_order_items");

frappe.pages["sales-order-items"].on_page_load = function (wrapper) {
	wrapper.sales_order_items = new srv_erp.sales_order_items.Page(wrapper);
};

frappe.pages["sales-order-items"].on_page_show = function (wrapper) {
	if (wrapper.sales_order_items && wrapper.sales_order_items.initialized) {
		wrapper.sales_order_items.refresh();
	}
};

srv_erp.sales_order_items.Page = class {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("Sales Order Items"),
			single_column: true,
		});
		this.currentPage = 1;
		this.pageSize = 20;
		this.requestSeq = 0;
		this.initialized = false;
		this.esc = (value) => frappe.utils.escape_html(String(value ?? ""));
		this.make();
		this.setDefaults().then(() => {
			this.initialized = true;
			this.refresh();
		});
	}

	make() {
		this.page.set_primary_action(__("Refresh"), () => this.refresh(), "refresh");
		this.$root = $('<div class="sales-order-items-page"></div>').appendTo(this.page.body);
		this.$filters = $('<div class="frappe-card soi-filters"></div>').appendTo(this.$root);

		const debouncedSearch = frappe.utils.debounce(() => {
			this.currentPage = 1;
			this.refresh();
		}, 300);

		this.filters = new frappe.ui.FieldGroup({
			body: this.$filters,
			fields: [
				{
					fieldname: "company",
					label: __("Company"),
					fieldtype: "Link",
					options: "Company",
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "warehouse",
					label: __("Stock Warehouse"),
					fieldtype: "Link",
					options: "Warehouse",
					get_query: () => {
						const company = this.filters.get_value("company");
						return company ? { filters: { company } } : {};
					},
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "customer",
					label: __("Customer"),
					fieldtype: "Link",
					options: "Customer",
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "item_code",
					label: __("Item"),
					fieldtype: "Link",
					options: "Item",
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "search",
					label: __("Search"),
					fieldtype: "Data",
					placeholder: __("Sales Order, Customer, Item..."),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "pending_only",
					label: __("Pending Only"),
					fieldtype: "Check",
					default: 1,
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "page_size",
					label: __("Rows"),
					fieldtype: "Select",
					options: "20\n50\n100",
					default: "20",
					change: () => this.onFilterChanged(),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "apply",
					label: __("Apply"),
					fieldtype: "Button",
					click: () => {
						this.currentPage = 1;
						this.refresh();
					},
				},
				{
					fieldname: "clear",
					label: __("Clear"),
					fieldtype: "Button",
					click: () => this.clearFilters(),
				},
			],
		});
		this.filters.make();
		this.filters.fields_dict.apply.$wrapper
			.add(this.filters.fields_dict.clear.$wrapper)
			.wrapAll('<div class="soi-filter-actions"></div>');

		this.filters.fields_dict.search.$input
			.on("input", debouncedSearch)
			.on("keydown", (e) => {
				if (e.key === "Enter") {
					e.preventDefault();
					this.currentPage = 1;
					this.refresh();
				}
			});

		this.$card = $('<div class="frappe-card soi-card"></div>').appendTo(this.$root);
		this.$toolbar = $(
			'<div class="soi-toolbar"><h4>' +
			__("Requested Stock & Sales Order Items") +
			'</h4><div class="soi-meta" role="status"></div></div>'
		).appendTo(this.$card);
		this.$meta = this.$toolbar.find(".soi-meta");
		this.$tableWrap = $('<div class="soi-scroll"></div>').appendTo(this.$card);
		this.$footer = $('<div class="soi-footer"></div>').appendTo(this.$card);
	}

	async setDefaults() {
		this._suppressChange = true;
		try {
			const defaultCompany =
				frappe.defaults.get_user_default("Company") ||
				frappe.defaults.get_global_default("company") ||
				"SRV Electricals";
			await this.filters.set_value("company", defaultCompany);
			await this.filters.set_value("pending_only", 1);
			await this.filters.set_value("page_size", "20");
		} finally {
			this._suppressChange = false;
		}
	}

	onFilterChanged() {
		if (this._suppressChange || !this.initialized) return;
		this.currentPage = 1;
		this.refresh();
	}

	async clearFilters() {
		this._suppressChange = true;
		try {
			await this.filters.set_value("warehouse", "");
			await this.filters.set_value("customer", "");
			await this.filters.set_value("item_code", "");
			await this.filters.set_value("search", "");
			await this.filters.set_value("pending_only", 1);
			await this.filters.set_value("page_size", "20");
		} finally {
			this._suppressChange = false;
		}
		this.currentPage = 1;
		this.refresh();
	}

	async refresh() {
		const seq = ++this.requestSeq;
		this.pageSize = cint(this.filters.get_value("page_size")) || 20;
		this.$meta.text(__("Loading..."));

		try {
			const r = await frappe.call({
				method: "srv_erp.selling.sales_items_api.get_grouped_sales_order_items",
				args: {
					page: this.currentPage,
					page_size: this.pageSize,
					company: this.filters.get_value("company") || "",
					pending_only: cint(this.filters.get_value("pending_only")),
					search: this.filters.get_value("search") || "",
					customer: this.filters.get_value("customer") || "",
					item_code: this.filters.get_value("item_code") || "",
					warehouse: this.filters.get_value("warehouse") || "",
				},
			});
			if (seq !== this.requestSeq) return;
			const payload = r.message || {};
			this.render(payload.data || [], payload.pagination || {});
		} catch (error) {
			if (seq !== this.requestSeq) return;
			this.$meta.text(__("Failed to load items"));
			this.$tableWrap.html(
				`<div class="soi-error">${this.esc(
					error?.message || __("Unable to fetch sales order items.")
				)}</div>`
			);
			this.$footer.empty();
		}
	}

	link(doctype, name, label) {
		return `<a href="/app/${frappe.router.slug(doctype)}/${encodeURIComponent(
			name
		)}">${this.esc(label || name)}</a>`;
	}

	qtyText(qty, uom) {
		const formatted = frappe.format(flt(qty), { fieldtype: "Float" }, { inline: true });
		return `${this.esc(formatted)} ${this.esc(uom || "")}`;
	}

	qtyCell(soQty, uom, stockQty, stockUom, conversionFactor, bold = false) {
		const hasSingleUom = Boolean(uom);
		const primary = hasSingleUom
			? this.qtyText(soQty, uom)
			: this.qtyText(stockQty, stockUom);
		const primaryHtml = bold ? `<strong>${primary}</strong>` : primary;
		const showStockSub =
			hasSingleUom && flt(conversionFactor) !== 1 && uom !== stockUom;
		const subHtml = showStockSub
			? `<span class="soi-sub">${this.qtyText(stockQty, stockUom)}</span>`
			: "";
		return `${primaryHtml}${subHtml}`;
	}

	deliveryBadge(dateStr) {
		if (!dateStr) return '<span class="text-muted">—</span>';
		const today = frappe.datetime.get_today();
		const cutoff = frappe.datetime.add_days(today, 2);
		const formatted = this.esc(frappe.datetime.str_to_user(dateStr));
		if (dateStr < today) {
			return `${formatted}<span class="soi-sub"><span class="indicator-pill red">${__(
				"Overdue"
			)}</span></span>`;
		}
		if (dateStr <= cutoff) {
			return `${formatted}<span class="soi-sub"><span class="indicator-pill orange">${__(
				"Due Soon"
			)}</span></span>`;
		}
		return formatted;
	}

	statusBadge(status) {
		const colorMap = {
			"To Deliver and Bill": "orange",
			"To Deliver": "orange",
			"To Bill": "blue",
			Completed: "green",
		};
		const color = colorMap[status] || "gray";
		return `<span class="indicator-pill ${color}">${this.esc(status)}</span>`;
	}

	render(rows, pagination) {
		const totalCount = cint(pagination.total_count);
		const page = cint(pagination.page) || 1;
		this.currentPage = page;

		this.$meta.text(
			__("Grouped by item · Priority: delivery within 2 days, then oldest order · {0} item(s)", [totalCount])
		);

		if (!rows.length) {
			this.$tableWrap.html(
				`<div class="soi-empty">${__(
					"No matching sales order items found."
				)}</div>`
			);
			this.renderFooter(pagination);
			return;
		}

		const body = rows
			.map((row) => {
				const stockSufficient = flt(row.available_qty) >= flt(row.pending_qty);
				const availClass =
					flt(row.pending_qty) > 0
						? stockSufficient
							? "text-success"
							: "text-danger"
						: "";
				const orderCount = cint(row.order_count);

				return `<tr>
					<td>${this.deliveryBadge(row.delivery_date)}</td>
					<td>${row.transaction_date
						? this.esc(frappe.datetime.str_to_user(row.transaction_date))
						: "—"
					}</td>
					<td>
						<button
							type="button"
							class="btn btn-xs btn-default soi-view-orders"
							data-item-code="${this.esc(row.item_code)}"
							data-item-name="${this.esc(row.item_name || row.item_code)}"
							data-company="${this.esc(row.company || "")}"
						>${__("View Sale Orders")}</button>
						<span class="soi-sub">${__("{0} order(s)", [orderCount])}</span>
					</td>
					<td class="soi-wrap">
						<div>${this.link("Item", row.item_code, row.item_name || row.item_code)}</div>
						<span class="soi-sub">${this.esc(row.item_code)}</span>
					</td>
					<td class="text-right">${this.qtyCell(
						row.so_requested_qty,
						row.uom,
						row.requested_qty,
						row.stock_uom,
						row.conversion_factor
					)}</td>
					<td class="text-right">${this.qtyCell(
						row.so_delivered_qty,
						row.uom,
						row.delivered_qty,
						row.stock_uom,
						row.conversion_factor
					)}</td>
					<td class="text-right">${this.qtyCell(
						row.so_pending_qty,
						row.uom,
						row.pending_qty,
						row.stock_uom,
						row.conversion_factor,
						true
					)}</td>
					<td class="text-right ${availClass}"><strong>${this.qtyText(
						row.available_qty,
						row.stock_uom
					)}</strong></td>
				</tr>`;
			})
			.join("");

		this.$tableWrap.html(`
			<table class="table table-bordered table-hover">
				<thead>
					<tr>
						<th>${__("Delivery Date")}</th>
						<th>${__("Order Date")}</th>
						<th>${__("Sales Order")}</th>
						<th>${__("Item")}</th>
						<th class="text-right">${__("Requested")}</th>
						<th class="text-right">${__("Delivered")}</th>
						<th class="text-right">${__("Manufacture Qty")}</th>
						<th class="text-right">${__("Available Stock")}</th>
					</tr>
				</thead>
				<tbody>${body}</tbody>
			</table>
		`);

		this.$tableWrap.find(".soi-view-orders").on("click", (e) => {
			const $btn = $(e.currentTarget);
			this.openSalesOrdersModal({
				itemCode: $btn.attr("data-item-code"),
				itemName: $btn.attr("data-item-name"),
				company: $btn.attr("data-company"),
			});
		});

		this.renderFooter(pagination);
	}

	async openSalesOrdersModal({ itemCode, itemName, company }) {
		const dialog = new frappe.ui.Dialog({
			title: __("Sales Orders — {0} ({1})", [itemName || itemCode, itemCode]),
			size: "large",
			fields: [{ fieldname: "orders_html", fieldtype: "HTML" }],
		});
		const $container = dialog.fields_dict.orders_html.$wrapper;
		$container.html(`<div class="soi-empty">${__("Loading sales orders...")}</div>`);
		dialog.show();

		try {
			const r = await frappe.call({
				method: "srv_erp.selling.sales_items_api.get_grouped_item_sales_orders",
				args: {
					page: 1,
					page_size: 200,
					company: company || this.filters.get_value("company") || "",
					pending_only: cint(this.filters.get_value("pending_only")),
					search: this.filters.get_value("search") || "",
					customer: this.filters.get_value("customer") || "",
					item_code: itemCode,
					warehouse: this.filters.get_value("warehouse") || "",
				},
			});
			const payload = r.message || {};
			const orderRows = payload.data || [];
			const totalCount = cint(payload.pagination?.total_count);

			if (!orderRows.length) {
				$container.html(`<div class="soi-empty">${__("No sales orders found.")}</div>`);
				return;
			}

			const noteHtml =
				totalCount > orderRows.length
					? `<div class="soi-meta" style="margin-bottom: 8px;">${__(
							"Showing first {0} of {1} sales order items",
							[orderRows.length, totalCount]
					  )}</div>`
					: "";

			const rowsHtml = orderRows
				.map(
					(orderRow) => `<tr>
						<td>
							<div>${this.link("Sales Order", orderRow.sales_order)}</div>
							<span class="soi-sub">${this.statusBadge(orderRow.status)}</span>
						</td>
						<td class="soi-wrap">${this.link(
							"Customer",
							orderRow.customer,
							orderRow.customer_name || orderRow.customer
						)}</td>
						<td class="text-right">${this.qtyCell(
							orderRow.so_requested_qty,
							orderRow.uom,
							orderRow.requested_qty,
							orderRow.stock_uom,
							orderRow.conversion_factor
						)}</td>
					</tr>`
				)
				.join("");

			$container.html(`
				${noteHtml}
				<div class="soi-scroll soi-modal-scroll">
					<table class="table table-bordered table-hover">
						<thead>
							<tr>
								<th>${__("Sales Order")}</th>
								<th>${__("Customer Name")}</th>
								<th class="text-right">${__("Requested Qty")}</th>
							</tr>
						</thead>
						<tbody>${rowsHtml}</tbody>
					</table>
				</div>
			`);
		} catch (error) {
			$container.html(
				`<div class="soi-error">${this.esc(
					error?.message || __("Unable to load sales orders.")
				)}</div>`
			);
		}
	}

	renderFooter(pagination) {
		const page = cint(pagination.page) || 1;
		const totalPages = cint(pagination.total_pages);
		const totalCount = cint(pagination.total_count);
		const hasPrev = Boolean(pagination.has_prev);
		const hasNext = Boolean(pagination.has_next);

		this.$footer.html(`
			<div class="text-muted">${__("Page {0} of {1} ({2} total)", [
			page,
			Math.max(totalPages, 1),
			totalCount,
		])}</div>
			<div class="soi-pager">
				<button type="button" class="btn btn-default btn-sm" data-prev ${hasPrev ? "" : "disabled"
			}>${__("Previous")}</button>
				<button type="button" class="btn btn-default btn-sm" data-next ${hasNext ? "" : "disabled"
			}>${__("Next")}</button>
			</div>
		`);

		this.$footer.find("[data-prev]").on("click", () => {
			if (hasPrev) {
				this.currentPage = Math.max(1, page - 1);
				this.refresh();
			}
		});
		this.$footer.find("[data-next]").on("click", () => {
			if (hasNext) {
				this.currentPage = page + 1;
				this.refresh();
			}
		});
	}
};
