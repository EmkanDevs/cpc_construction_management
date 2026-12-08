frappe.provide("cpc_construction_management.project_financial_summary");

const GL_DETAIL_METHOD =
	"cpc_construction_management.cpc_construction_management.page.project_financial_summary.gl_detail.get_gl_detail";

cpc_construction_management.project_financial_summary.GLDetailTab = class GLDetailTab {
	constructor(view, $container) {
		this.view = view;
		this.$container = $container;
		this.page_no = 1;
		this.loaded_key = null;
		this.result = null;
		this.controls = {};
		this.render_shell();
		this.make_filters();
		this.bind_events();
	}

	// Called when the tab opens or the project/period changes.
	refresh(force = false) {
		const key = JSON.stringify(this.request_args());
		if (!force && key === this.loaded_key) return;
		this.page_no = 1;
		this.load();
	}

	request_args(extra = {}) {
		const period = this.view.data?.period || {};
		return {
			project: this.view.selected_project,
			from_date: period.from_date || this.view.from_date,
			to_date: period.to_date || this.view.to_date,
			voucher_type: this.controls.voucher_type?.get_value() || undefined,
			voucher_subtype: this.controls.voucher_subtype?.get_value() || undefined,
			account_type: this.controls.account_type?.get_value() || undefined,
			account: this.controls.account?.get_value() || undefined,
			department: this.controls.department?.get_value() || undefined,
			...extra,
		};
	}

	async load() {
		const args = this.request_args({ page: this.page_no });
		if (!args.project || !args.from_date || !args.to_date) return;

		this.$container.find("[data-gl-body]").html(this.loading_html());
		try {
			const res = await frappe.call({ method: GL_DETAIL_METHOD, type: "GET", args });
			this.result = res.message;
			this.loaded_key = JSON.stringify(this.request_args());
			this.render_result();
		} catch (err) {
			this.$container.find("[data-gl-body]").html(
				`<div class="pfs-gl-empty">${__("Could not load ledger entries.")}</div>`
			);
		}
	}

	columns() {
		return [
			{ label: __("Posting Date"), field: "posting_date" },
			{ label: __("Year"), field: "year" },
			{ label: __("Quarter"), field: "quarter_name" },
			{ label: __("Month"), field: "month_name" },
			{ label: __("Voucher Type"), field: "voucher_type" },
			{ label: __("Voucher Sub-Type"), field: "voucher_subtype" },
			{ label: __("Voucher No"), field: "voucher_no" },
			{ label: __("Account Type"), field: "root_type" },
			{ label: __("Account"), field: "account" },
			{ label: __("Debit"), field: "debit", numeric: true },
			{ label: __("Credit"), field: "credit", numeric: true },
			{ label: __("Net"), field: "net", numeric: true },
			{ label: __("Department"), field: "department" },
			{ label: __("Remarks"), field: "remarks" },
		];
	}

	render_shell() {
		this.$container.html(`
			<div class="pfs-gl-filters" data-gl-filters></div>
			<div data-gl-body></div>
		`);
	}

	make_filters() {
		const defs = [
			{ fieldname: "voucher_type", label: __("Voucher Type"), fieldtype: "Link", options: "DocType" },
			{ fieldname: "voucher_subtype", label: __("Voucher Sub-Type"), fieldtype: "Data" },
			{
				fieldname: "account_type",
				label: __("Account Type"),
				fieldtype: "Select",
				options: ["", "Income", "Expense"],
			},
			{ fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Account" },
			{ fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Department" },
		];
		const $filters = this.$container.find("[data-gl-filters]");

		defs.forEach((def) => {
			const $wrap = $('<div class="pfs-gl-filter"></div>').appendTo($filters);
			this.controls[def.fieldname] = frappe.ui.form.make_control({
				df: { ...def, change: () => this.refresh() },
				parent: $wrap,
				render_input: true,
			});
		});
	}

	bind_events() {
		this.$container.on("click", "[data-gl-page]", (e) => {
			this.page_no += $(e.currentTarget).data("gl-page") === "next" ? 1 : -1;
			this.load();
		});
	}

	render_result() {
		const { rows, totals } = this.result;
		const html = rows.length
			? this.totals_html(totals) + this.table_html(rows) + this.pager_html(totals.count)
			: `<div class="pfs-gl-empty">${__("No ledger entries found for this Project and period.")}</div>`;
		this.$container.find("[data-gl-body]").html(html);
	}

	totals_html(totals) {
		const cards = [
			[__("Entries"), totals.count, false],
			[__("Total Debit"), totals.debit, true],
			[__("Total Credit"), totals.credit, true],
			[__("Expense (Dr - Cr)"), totals.expense, true],
			[__("Income (Cr - Dr)"), totals.income, true],
		];
		const items = cards.map(([label, value, is_money]) => `
			<div class="pfs-gl-total">
				<div class="pfs-card-label">${label}</div>
				<strong>${is_money ? this.view.format_number(value) : value}</strong>
			</div>`).join("");
		return `<div class="pfs-gl-totals">${items}</div>`;
	}

	table_html(rows) {
		const cols = this.columns();
		const head = cols.map((c) => `<th class="${c.numeric ? "pfs-gl-num" : ""}">${c.label}</th>`).join("");
		const body = rows.map((r) => `<tr>${cols.map((c) => this.cell_html(r, c)).join("")}</tr>`).join("");
		return `
			<div class="pfs-gl-table-wrap">
				<table class="pfs-doc-table pfs-gl-table">
					<thead><tr>${head}</tr></thead>
					<tbody>${body}</tbody>
				</table>
			</div>`;
	}

	cell_html(row, col) {
		const value = row[col.field];
		if (col.numeric) return `<td class="pfs-gl-num">${this.view.format_number(value)}</td>`;
		if (col.field === "voucher_no") {
			const href = frappe.utils.get_form_link(row.voucher_type, value);
			return `<td><a class="pfs-doc-link" href="${href}" target="_blank">${frappe.utils.escape_html(value)}</a></td>`;
		}
		if (col.field === "posting_date") return `<td>${frappe.datetime.str_to_user(value)}</td>`;
		return `<td>${frappe.utils.escape_html(String(value ?? ""))}</td>`;
	}

	pager_html(total) {
		const size = this.result.page_size;
		const last_page = Math.max(1, Math.ceil(total / size));
		const start = (this.page_no - 1) * size + 1;
		const end = Math.min(total, this.page_no * size);
		return `
			<div class="pfs-gl-pager">
				<span>${__("Showing {0} to {1} of {2}", [start, end, total])}</span>
					<span>${__("Page {0} of {1}", [this.page_no, last_page])}</span>
				<button class="btn btn-default btn-xs" data-gl-page="prev" ${this.page_no <= 1 ? "disabled" : ""}>${__("Previous")}</button>
				<button class="btn btn-default btn-xs" data-gl-page="next" ${this.page_no >= last_page ? "disabled" : ""}>${__("Next")}</button>
			</div>`;
	}

	loading_html() {
		return `<div class="pfs-loading-state"><div class="pfs-spinner"></div><div>${__("Loading ledger entries...")}</div></div>`;
	}
};
