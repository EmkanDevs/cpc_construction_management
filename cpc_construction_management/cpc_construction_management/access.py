"""Record-level access checks shared by the CPC whitelisted methods.

Frappe lets any logged-in user (portal users included) call a whitelisted
method, so each method must check access to the record it reads or changes.

Many CPC users (Purchase, MR, Projects Manager, IRPO Progress Approver) cannot
read Task, but almost every role can read Project. Methods used by those users
therefore check the IRPO's Project, which still respects User Permissions.
"""

import frappe


def require_desk_user():
	"""Throw PermissionError for portal (Website) users.

	On this site the "All" role can read Project, and portal users have "All",
	so a Project check alone does not keep them out of CPC data.
	"""
	if frappe.session.user == "Administrator":
		return
	if frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User":
		frappe.throw(frappe._("Not permitted"), frappe.PermissionError)


def check_project_read(project):
	"""Throw PermissionError unless a desk user can read this Project."""
	require_desk_user()
	if not project:
		frappe.throw(frappe._("Project is required."))
	frappe.has_permission("Project", "read", doc=project, throw=True)


def check_irpo_project_read(task):
	"""Throw PermissionError unless the user can read the Project of this IRPO Task."""
	project = frappe.db.get_value("Task", task, "project")
	if not project:
		frappe.throw(frappe._("IRPO {0} not found or has no Project.").format(task))
	check_project_read(project)
	return project


def check_task_read(task):
	"""Throw PermissionError unless the user can read this Task (Task form buttons)."""
	frappe.has_permission("Task", "read", doc=task, throw=True)
