// Blanket Order: Get IRPO Items (Subcontractor rows of an IRPO).
const BO_IRPO_API =
	"cpc_construction_management.cpc_construction_management.budget.irpo_blanket_order";

frappe.ui.form.on("Blanket Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0 || !frm.doc.cpc_is_subcontracting) return;
		if (frm.doc.blanket_order_type !== "Purchasing") return;
		frm.add_custom_button(__("Get IRPO Items"), () => {
			if (!frm.doc.project) {
				frappe.msgprint(__("Please select a Project first."));
				frm.scroll_to_field("project");
				return;
			}
			open_irpo_dialog(frm);
		});
	},

	cpc_is_subcontracting(frm) {
		frm.trigger("refresh");
	},
});

function open_irpo_dialog(frm) {
	let rows = [];
	let datatable = null;
	let req_id = 0;
	let loaded_irpo = null;

	const d = new frappe.ui.Dialog({
		title: __("Get IRPO Items"),
		size: "extra-large",
		fields: [
			{
				fieldname: "project",
				fieldtype: "Link",
				options: "Project",
				label: __("Project"),
				default: frm.doc.project,
				read_only: 1,
			},
			{ fieldtype: "Column Break" },
			{
				fieldname: "irpo",
				fieldtype: "Link",
				options: "Task",
				label: __("IRPO"),
				reqd: 1,
				get_query: () => ({
					query: `${BO_IRPO_API}.irpo_task_query`,
					filters: { project: frm.doc.project },
				}),
				onchange: () => load(),
			},
			{ fieldtype: "Section Break" },
			{ fieldname: "results", fieldtype: "HTML" },
		],
		primary_action_label: __("Get Items"),
		primary_action() {
			const selected = get_selected();
			if (!selected.length) {
				frappe.msgprint(__("Please select at least one item row."));
				return;
			}
			fetch_items(
				frm,
				selected.map((r) => ({ irpo: r.irpo, item_type: r.item_type, row_name: r.row_name })),
				d
			);
		},
	});

	const $res = d.fields_dict.results.$wrapper;
	$res.html(`<div class="bo-irpo-table"></div><div class="bo-irpo-empty text-muted text-center" style="padding:30px 0"></div>`);

	function load() {
		const irpo = d.get_value("irpo");
		// The Link field also fires change on blur; reloading would clear the user's ticks.
		if ((irpo || null) === loaded_irpo) return;
		loaded_irpo = irpo || null;
		rows = [];
		if (!irpo) {
			render(__("Select an IRPO to see its Subcontractor items."));
			return;
		}
		const my_req = ++req_id;
		frappe.call({
			method: `${BO_IRPO_API}.get_subcontract_rows`,
			args: { project: frm.doc.project, irpo },
			callback: (r) => {
				if (my_req !== req_id) return;
				rows = r.message || [];
				render(__("This IRPO has no Subcontractor items."));
			},
		});
	}

	function render(empty_message) {
		const pill = (v) =>
			`<span class="indicator-pill ${v === "Planned" ? "green" : "orange"} no-indicator-dot">${__(v)}</span>`;
		const columns = [
			{ id: "item_type", name: __("Planned / Unplanned"), width: 150, format: pill },
			{ id: "item_code", name: __("Item Code"), width: 130 },
			{ id: "item_name", name: __("Item Name"), width: 220 },
			{ id: "irpo_item_type", name: __("IRPO Item Type"), width: 130 },
			{ id: "uom", name: __("UOM"), width: 80 },
			{ id: "source_qty", name: __("Source Qty"), width: 110, align: "right" },
			{ id: "available_qty", name: __("IRPO Available Qty"), width: 150, align: "right" },
		];
		const $table = $res.find(".bo-irpo-table").empty();
		const $empty = $res.find(".bo-irpo-empty");
		datatable = null;
		if (!rows.length) {
			$empty.text(empty_message).show();
			return;
		}
		$empty.hide();
		const DT = frappe.DataTable || window.DataTable;
		datatable = new DT($table.get(0), {
			columns,
			data: rows,
			layout: "fixed",
			serialNoColumn: false,
			checkboxColumn: true,
			cellHeight: 35,
			disableReorderColumn: true,
			noDataMessage: " ",
		});
	}

	function get_selected() {
		if (!datatable) return [];
		return datatable.rowmanager
			.getCheckedRows()
			.map((i) => datatable.datamanager.data[i])
			.filter(Boolean);
	}

	d.show();
	render(__("Select an IRPO to see its Subcontractor items."));
}

function fetch_items(frm, selections, dialog) {
	frappe.call({
		method: `${BO_IRPO_API}.get_subcontract_items_for_blanket_order`,
		args: { project: frm.doc.project, selections },
		freeze: true,
		callback: async (r) => {
			const sources = r.message || [];
			// ERPNext allows an Item only once per Blanket Order: skip items already present.
			const existing = new Set((frm.doc.items || []).map((i) => i.item_code));
			let added = 0;
			let skipped = 0;

			for (const s of sources) {
				if (existing.has(s.item_code)) {
					skipped++;
					continue;
				}
				existing.add(s.item_code);
				const child = frm.add_child("items");
				// Item first, so the standard item handler cannot overwrite later values.
				await frappe.model.set_value(child.doctype, child.name, "item_code", s.item_code);
				await frappe.model.set_value(child.doctype, child.name, {
					item_name: s.item_name,
					custom_uom: s.uom,
					qty: s.qty,
					project: s.project,
					task: s.task,
					cpc_irpo_budget_row_ref: s.budget_row_ref || "",
					cpc_irpo_unplanned_row_ref: s.unplanned_row_ref || "",
				});
				added++;
			}

			// Drop the blank placeholder row of a new document; keep user-entered rows.
			frm.doc.items = (frm.doc.items || []).filter((i) => i.item_code);
			frm.doc.items.forEach((i, idx) => (i.idx = idx + 1));
			frm.refresh_field("items");
			dialog.hide();

			if (added) {
				frappe.show_alert({
					message: __("Fetched {0} item row(s). Please review Qty and enter the agreed Rate.", [added]),
					indicator: "green",
				});
			}
			if (skipped) {
				frappe.show_alert({
					message: __("{0} row(s) were skipped because the item is already in the table.", [skipped]),
					indicator: "orange",
				});
			}
		},
	});
}
