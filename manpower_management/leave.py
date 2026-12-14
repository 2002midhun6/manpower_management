"""
Milestone 4 - Leave flow.

Case A - worker has NO work on the leave dates:
    HR approves as normal. HRMS marks attendance "On Leave" and allocation.py
    stops offering the worker for those dates.

Case B - worker HAS work on the leave dates:
    1. Leave is saved      -> we detect the clash, replacement_status = "Pending"
    2. HR clicks "Inform Allocation Manager"   -> "AM Informed" + notification to AMs
    3. AM clicks "Replace Workers", picks a free worker per day (or none)
       -> old assignment = "Replaced", new assignment created for the temp worker
    4. When no clash is left -> "Replacement Done" + notification to HR
    5. HR approves. Approval is BLOCKED while any clash is left.
"""

import frappe
from frappe import _
from frappe.utils import format_date, format_time, getdate

from manpower_management.allocation import ACTIVE, get_free_same_designation, swap_worker

# ---------------------------------------------------------------- setup (runs after every `bench migrate`)


def setup_customizations():
	"""Custom fields on Leave Application + read access for Allocation Manager."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Leave Application": [
				{
					"fieldname": "mm_work_clash_section",
					"fieldtype": "Section Break",
					"label": "Assigned Work During Leave",
					"insert_after": "status",
					"depends_on": "eval:doc.replacement_status && doc.replacement_status!='Not Needed'",
				},
				{
					"fieldname": "replacement_status",
					"fieldtype": "Select",
					"label": "Replacement Status",
					"options": "\nNot Needed\nPending\nAM Informed\nReplacement Done",
					"read_only": 1,
					"in_list_view": 1,
					"in_standard_filter": 1,
					"insert_after": "mm_work_clash_section",
				},
				{
					"fieldname": "clash_details",
					"fieldtype": "Small Text",
					"label": "Work on Leave Dates",
					"read_only": 1,
					"insert_after": "replacement_status",
				},
			]
		},
		update=True,
	)

	# Allocation Manager must be able to open Leave Applications (to replace workers)
	# and see Employees / Customers in links.
	for doctype in ("Leave Application", "Leave Type", "Employee", "Customer", "Designation"):
		if not frappe.db.exists(
			"Custom DocPerm", {"parent": doctype, "role": "Allocation Manager", "permlevel": 0}
		):
			from frappe.permissions import add_permission

			add_permission(doctype, "Allocation Manager", 0, "read")


# ---------------------------------------------------------------- helpers


def get_clashing_assignments(employee, from_date, to_date):
	"""Active Work Assignments of this employee inside the leave dates."""
	return frappe.get_all(
		"Work Assignment",
		filters={
			"employee": employee,
			"status": ACTIVE,
			"date": ["between", [getdate(from_date), getdate(to_date)]],
		},
		fields=["name", "service_request", "customer", "designation", "date", "from_time", "to_time"],
		order_by="date asc, from_time asc",
	)


def describe(a):
	t = f"{format_time(a.from_time, 'HH:mm')} - {format_time(a.to_time, 'HH:mm')}"
	return f"{format_date(a.date, 'EEE dd MMM')} · {t} · {a.customer} ({a.service_request})"


def users_with_role(role):
	users = frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent")
	return [
		u
		for u in set(users)
		if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")
	]


def notify(users, subject, leave_name):
	if not users:
		return
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	enqueue_create_notification(
		users,
		{
			"type": "Alert",
			"document_type": "Leave Application",
			"document_name": leave_name,
			"subject": subject,
			"from_user": frappe.session.user,
		},
	)


# ---------------------------------------------------------------- hook: Leave Application validate


def validate_leave_application(doc, method=None):
	clashes = get_clashing_assignments(doc.employee, doc.from_date, doc.to_date)
	doc.clash_details = "\n".join(describe(a) for a in clashes)

	if clashes:
		if doc.replacement_status not in ("Pending", "AM Informed"):
			doc.replacement_status = "Pending"
	else:
		# clash existed before and is gone now -> replacement was done
		if doc.replacement_status in ("Pending", "AM Informed", "Replacement Done"):
			doc.replacement_status = "Replacement Done"
		else:
			doc.replacement_status = "Not Needed"

	if doc.status == "Approved" and clashes:
		frappe.throw(
			_(
				"{0} still has {1} assigned work slot(s) on these dates. "
				"Inform the Allocation Manager and wait for the replacement before approving."
			).format(doc.employee_name, len(clashes)),
			title=_("Replacement needed"),
		)


# ---------------------------------------------------------------- HR action


@frappe.whitelist()
def inform_allocation_manager(leave_application):
	doc = frappe.get_doc("Leave Application", leave_application)
	doc.check_permission("write")

	clashes = get_clashing_assignments(doc.employee, doc.from_date, doc.to_date)
	if not clashes:
		frappe.throw(_("No assigned work on these dates. No replacement needed."))

	doc.db_set("replacement_status", "AM Informed")
	doc.add_comment("Info", _("HR informed the Allocation Manager to arrange a replacement."))

	ams = users_with_role("Allocation Manager")
	notify(
		ams,
		_("Replacement needed: {0} is on leave {1} to {2} ({3} work slot(s))").format(
			doc.employee_name, format_date(doc.from_date), format_date(doc.to_date), len(clashes)
		),
		doc.name,
	)
	return {"notified": len(ams)}


# ---------------------------------------------------------------- Allocation Manager actions


@frappe.whitelist()
def get_replacement_options(leave_application):
	"""For every clashing slot, the free workers with the same designation."""
	doc = frappe.get_doc("Leave Application", leave_application)
	doc.check_permission("read")
	frappe.has_permission("Work Assignment", "write", throw=True)

	out = []
	for a in get_clashing_assignments(doc.employee, doc.from_date, doc.to_date):
		free = get_free_same_designation(a.designation, a.date, a.from_time, a.to_time, doc.employee)
		out.append({"assignment": a.name, "label": describe(a), "free": free})
	return out


@frappe.whitelist()
def replace_workers(leave_application, replacements):
	"""replacements = [{"assignment": "WA-00001", "employee": "HR-EMP-00003" or ""}, ...]
	Empty employee = just take the worker off (no replacement found)."""
	replacements = frappe.parse_json(replacements) or []
	doc = frappe.get_doc("Leave Application", leave_application)
	doc.check_permission("read")
	frappe.has_permission("Work Assignment", "write", throw=True)

	done, removed = 0, 0
	for r in replacements:
		old = frappe.get_doc("Work Assignment", r.get("assignment"))

		# safety: only touch this employee's active work inside the leave dates
		if (
			old.employee != doc.employee
			or old.status != ACTIVE
			or not (getdate(doc.from_date) <= getdate(old.date) <= getdate(doc.to_date))
		):
			continue

		# old worker off, temporary worker on (or nobody if employee is empty)
		swap_worker(
			old,
			new_employee=r.get("employee"),
			remarks=_("Temporary replacement for {0} (leave {1})").format(old.employee_name, doc.name),
			leave_application=doc.name,
		)
		if r.get("employee"):
			done += 1
		else:
			removed += 1

	remaining = get_clashing_assignments(doc.employee, doc.from_date, doc.to_date)
	if not remaining and (done or removed):
		doc.db_set("replacement_status", "Replacement Done")
		doc.db_set("clash_details", "")
		doc.add_comment(
			"Info",
			_("Allocation Manager finished the replacement: {0} replaced, {1} removed without replacement.").format(
				done, removed
			),
		)
		hr_users = [doc.leave_approver] if doc.leave_approver else users_with_role("HR Manager")
		notify(
			hr_users,
			_("Replacement done for {0}. Leave {1} can be approved now.").format(doc.employee_name, doc.name),
			doc.name,
		)

	return {"replaced": done, "removed": removed, "remaining": len(remaining)}
