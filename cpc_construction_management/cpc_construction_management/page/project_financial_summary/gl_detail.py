import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

PAGE_SIZE = 15


@frappe.whitelist(methods=["GET"])
def get_gl_detail(
	project: str,
	from_date: str,
	to_date: str,
	voucher_type: str | None = None,
	voucher_subtype: str | None = None,
	account_type: str | None = None,
	account: str | None = None,
	department: str | None = None,
	page: int = 1,
) -> dict:
	"""GL Entry lines of one Project, like the GL Detailed Cost Data report."""
	filters = {
		"voucher_type": voucher_type,
		"voucher_subtype": voucher_subtype,
		"account_type": account_type,
		"account": account,
		"department": department,
	}
	return GLDetail(project, from_date, to_date, filters).fetch(cint(page))


class GLDetail:
	def __init__(self, project, from_date, to_date, filters):
		self.project = project
		self.from_date = getdate(from_date)
		self.to_date = getdate(to_date)
		self.filters = filters
		self.check_access()

	def fetch(self, page=1):
		values = self.build_values()
		page = max(page, 1)
		offset = (page - 1) * PAGE_SIZE
		return {
			"rows": self.get_rows(values, PAGE_SIZE, offset),
			"totals": self.get_totals(values),
			"page": page,
			"page_size": PAGE_SIZE,
		}

	def check_access(self):
		if not self.project:
			frappe.throw(_("Project is required"), frappe.MandatoryError)
		if self.from_date > self.to_date:
			frappe.throw(_("Period From cannot be after Period To"), frappe.ValidationError)
		if not frappe.has_permission("Project", "read", self.project):
			frappe.throw(_("Not permitted to view Project {0}").format(self.project), frappe.PermissionError)
		if not frappe.has_permission("GL Entry", "read"):
			frappe.throw(_("Not permitted to view ledger entries"), frappe.PermissionError)

	def build_values(self):
		"""Optional filters are NULL when unset, so the SQL below stays static."""
		account_type = self.filters.get("account_type")
		return {
			"project": self.project,
			"from_date": self.from_date,
			"to_date": self.to_date,
			"voucher_type": self.filters.get("voucher_type") or None,
			"voucher_subtype": self.filters.get("voucher_subtype") or None,
			"account": self.filters.get("account") or None,
			"department": self.filters.get("department") or None,
			"account_type": account_type if account_type in ("Income", "Expense") else None,
		}

	def get_rows(self, values, limit, offset):
		return frappe.db.sql(
			"""
			SELECT
				gle.posting_date, YEAR(gle.posting_date) AS year,
				CONCAT('Q', QUARTER(gle.posting_date)) AS quarter_name,
				MONTHNAME(gle.posting_date) AS month_name,
				gle.voucher_type, gle.voucher_subtype, gle.voucher_no,
				acc.root_type, gle.account, gle.debit, gle.credit,
				(gle.credit - gle.debit) AS net,
				gle.department, gle.remarks
			FROM `tabGL Entry` gle
			INNER JOIN `tabAccount` acc ON acc.name = gle.account
			WHERE gle.is_cancelled = 0
				AND gle.project = %(project)s
				AND acc.root_type IN ('Income', 'Expense')
				AND gle.posting_date BETWEEN %(from_date)s AND %(to_date)s
				AND (%(voucher_type)s IS NULL OR gle.voucher_type = %(voucher_type)s)
				AND (%(voucher_subtype)s IS NULL OR gle.voucher_subtype = %(voucher_subtype)s)
				AND (%(account)s IS NULL OR gle.account = %(account)s)
				AND (%(department)s IS NULL OR gle.department = %(department)s)
				AND (%(account_type)s IS NULL OR acc.root_type = %(account_type)s)
			ORDER BY gle.posting_date, gle.creation
			LIMIT %(limit)s OFFSET %(offset)s
			""",
			{**values, "limit": limit, "offset": offset},
			as_dict=True,
		)

	def get_totals(self, values):
		row = frappe.db.sql(
			"""
			SELECT
				COUNT(*) AS count,
				SUM(gle.debit) AS debit,
				SUM(gle.credit) AS credit,
				SUM(CASE WHEN acc.root_type = 'Expense' THEN gle.debit - gle.credit ELSE 0 END) AS expense,
				SUM(CASE WHEN acc.root_type = 'Income' THEN gle.credit - gle.debit ELSE 0 END) AS income
			FROM `tabGL Entry` gle
			INNER JOIN `tabAccount` acc ON acc.name = gle.account
			WHERE gle.is_cancelled = 0
				AND gle.project = %(project)s
				AND acc.root_type IN ('Income', 'Expense')
				AND gle.posting_date BETWEEN %(from_date)s AND %(to_date)s
				AND (%(voucher_type)s IS NULL OR gle.voucher_type = %(voucher_type)s)
				AND (%(voucher_subtype)s IS NULL OR gle.voucher_subtype = %(voucher_subtype)s)
				AND (%(account)s IS NULL OR gle.account = %(account)s)
				AND (%(department)s IS NULL OR gle.department = %(department)s)
				AND (%(account_type)s IS NULL OR acc.root_type = %(account_type)s)
			""",
			values,
			as_dict=True,
		)[0]
		return {key: flt(value, 2) if key != "count" else cint(value) for key, value in row.items()}
