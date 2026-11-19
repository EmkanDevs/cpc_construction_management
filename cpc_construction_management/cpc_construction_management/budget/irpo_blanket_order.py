"""Blanket Order: fetch Subcontractor item rows from an IRPO.

An IRPO is an existing executable Task. This module only READS IRPO data. It never
writes to the IRPO Quantity Ledger, the budget or the progress. Like the Purchase
Order fetch, picked rows fill only the columns the table already has.
"""

import frappe
from frappe import _
from frappe.utils import flt

from cpc_construction_management.cpc_construction_management.budget.irpo_budget import (
	validate_irpo_is_usable,
)
from cpc_construction_management.cpc_construction_management.budget.irpo_po_direct_fetch import (
	ITEM_TYPES,
)

SUBCONTRACT_TYPE = "Subcontractor"  # option of the IRPO Item Type master
CLOSED_STATUSES = ["Closed", "Cancelled"]

def _parse_json(value):
	return frappe.parse_json(value) if isinstance(value, str) else value


def _check_read_access(project, task):
	frappe.has_permission("Project", "read", doc=project, throw=True)
	frappe.has_permission("Task", "read", doc=task, throw=True)


def resolve_source(project, task, item_type, source_row, check_permission=True):
	"""Return the verified source details of one IRPO item row, or throw.

	Nothing the client sends is trusted: the Task, the child row, its parent
	and its Subcontractor classification are all read from the database.
	"""
	if not project:
		frappe.throw(_("Please select a Project first."))
	if item_type not in ITEM_TYPES:
		frappe.throw(_("Invalid IRPO item source {0}. It must be Planned or Unplanned.").format(item_type))
	if not (task and source_row):
		frappe.throw(_("IRPO Task and source row are required."))
	if not frappe.db.exists("Task", task):
		frappe.throw(_("IRPO {0} no longer exists.").format(task))

	if check_permission:
		_check_read_access(project, task)

	# Task must be an executable IRPO of this Project (not a BOQ group Task).
	validate_irpo_is_usable(task, project=project)

	cfg = ITEM_TYPES[item_type]
	fields = ["name", "item", "uom", "qty", "irpo_available_qty", "irpo_item_type"]
	if item_type == "Unplanned":
		fields.append("unplanned_row_ref")
	row = frappe.db.get_value(
		cfg["doctype"],
		{
			"name": source_row,
			"parent": task,
			"parenttype": "Task",
			"parentfield": cfg["field"],
		},
		fields,
		as_dict=True,
	)
	if not row:
		frappe.throw(
			_(
				"The {0} item row {1} no longer exists in IRPO {2}. "
				"Please remove it from the Items table and fetch again."
			).format(item_type, source_row, task)
		)
	if row.irpo_item_type != SUBCONTRACT_TYPE:
		frappe.throw(
			_(
				"The {0} item row {1} of IRPO {2} is no longer classified as {3} (it is {4}). "
				"Please remove it from the Items table."
			).format(item_type, source_row, task, SUBCONTRACT_TYPE, row.irpo_item_type or _("not set"))
		)

	uom = row.uom or frappe.db.get_value("Item", row["item"], "stock_uom")
	return frappe._dict(
		project=project,
		task=task,
		item_type=item_type,
		source_row=row.name,
		item_code=row["item"],
		uom=uom,
		source_qty=flt(row.qty),
		available_qty=flt(row.irpo_available_qty),
		budget_row_ref=row.name if item_type == "Planned" else "",
		unplanned_row_ref=row.get("unplanned_row_ref") or "" if item_type == "Unplanned" else "",
	)


def _subcontract_task_names(project):
	"""Names of the Tasks of this Project having at least one Subcontractor row."""
	names = set()
	for cfg in ITEM_TYPES.values():
		names.update(
			frappe.db.sql_list(
				f"""
				select distinct c.parent
				from `tab{cfg["doctype"]}` c
				inner join `tabTask` t on t.name = c.parent
				where c.parenttype = 'Task'
					and c.parentfield = %(field)s
					and c.irpo_item_type = %(type)s
					and t.project = %(project)s
				""",
				{"field": cfg["field"], "type": SUBCONTRACT_TYPE, "project": project},
			)
		)
	return list(names)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def irpo_task_query(doctype, txt, searchfield, start, page_len, filters):
	"""Link query of the popup IRPO selector.

	Lists only executable IRPOs of the Blanket Order Project that have at least one
	Subcontractor item row. Uses frappe.get_list, so user permissions apply.
	"""
	project = (_parse_json(filters) or {}).get("project")
	if not project:
		return []
	names = _subcontract_task_names(project)
	if not names:
		return []
	return frappe.get_list(
		"Task",
		filters={
			"project": project,
			"cpc_is_irpo": 1,
			"cpc_node_type": "IRPO",
			"is_group": 0,
			"status": ["not in", CLOSED_STATUSES],
			"name": ["in", names],
		},
		or_filters={"name": ["like", f"%{txt}%"], "subject": ["like", f"%{txt}%"]},
		fields=["name", "subject"],
		order_by="name",
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)


@frappe.whitelist()
def get_subcontract_rows(project, irpo):
	"""Read-only list of the Subcontractor rows (planned + unplanned) of one IRPO."""
	if not project:
		frappe.throw(_("Please select a Project first."))
	if not irpo:
		return []
	_check_read_access(project, irpo)
	task = validate_irpo_is_usable(irpo, project=project)

	rows = []
	for item_type, cfg in ITEM_TYPES.items():
		for row in task.get(cfg["field"]) or []:
			if row.irpo_item_type != SUBCONTRACT_TYPE or not row.item:
				continue
			rows.append(
				{
					"irpo": task.name,
					"task_subject": task.subject,
					"item_type": item_type,
					"row_name": row.name,
					"item_code": row.item,
					"item_name": frappe.db.get_value("Item", row.item, "item_name"),
					"irpo_item_type": row.irpo_item_type,
					"uom": row.uom or frappe.db.get_value("Item", row.item, "stock_uom"),
					"source_qty": flt(row.qty),
					# Existing CPC per-row column, kept up to date by the IRPO ledger.
					"available_qty": flt(row.irpo_available_qty),
				}
			)
	return rows


@frappe.whitelist()
def get_subcontract_items_for_blanket_order(project, selections):
	"""Re-validate the picked rows on the server and return the data to add.

	`selections` is a list of {irpo, item_type, row_name}. The returned rows are
	built only from the database, never from the client payload.
	"""
	selections = _parse_json(selections) or []
	if not selections:
		frappe.throw(_("Select at least one item row."))

	result, seen = [], set()
	for sel in selections:
		src = resolve_source(project, sel.get("irpo"), sel.get("item_type"), sel.get("row_name"))
		key = (src.task, src.item_type, src.source_row)
		if key in seen:
			continue
		seen.add(key)
		item_name = frappe.db.get_value("Item", src.item_code, "item_name")
		src.update(
			item_name=item_name,
			# Qty is only a suggestion; the user reviews it in the Items table.
			qty=src.available_qty if src.available_qty > 0 else src.source_qty,
		)
		result.append(src)
	return result


def validate_subcontract_blanket_order(doc, method=None):
	"""validate hook for Blanket Order: Project is mandatory for Subcontracting."""
	if doc.docstatus == 2 or not doc.get("cpc_is_subcontracting"):
		return
	if doc.blanket_order_type != "Purchasing":
		frappe.throw(_("Subcontracting is allowed only on a Purchasing Blanket Order."))
	if not doc.project:
		frappe.throw(_("Project is mandatory when Subcontracting is checked."))
