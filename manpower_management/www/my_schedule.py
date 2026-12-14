"""
/my-schedule - the logged-in employee's work as a simple list.
Today / Upcoming / Recent (last 14 days) + their leave applications.
"""

import frappe
from frappe import _
from frappe.utils import add_days, format_date, format_time, getdate, today

from manpower_management.portal import badge, leave_balance, setup_page

no_cache = 1


def get_context(context):
	setup_page(context, "my-schedule", "My Schedule", ("Employee",))

	employee = frappe.db.get_value(
		"Employee",
		{"user_id": frappe.session.user, "status": "Active"},
		["name", "employee_name", "designation"],
		as_dict=True,
	)
	context.employee = employee
	if not employee:
		return context

	now = getdate(today())
	rows = frappe.get_all(
		"Work Assignment",
		filters={
			"employee": employee.name,
			"date": [">=", add_days(now, -14)],
			"status": ["in", ["Assigned", "Completed", "Replaced"]],
		},
		fields=["name", "service_request", "customer", "date", "from_time", "to_time", "status", "remarks"],
		order_by="date asc, from_time asc",
	)
	for r in rows:
		r.date_label = format_date(r.date, "EEE, dd MMM yyyy")
		r.time_label = f"{format_time(r.from_time, 'HH:mm')} - {format_time(r.to_time, 'HH:mm')}"
		r.badge = badge(r.status)

	# jobs the employee still has to do; replaced ones are only counted
	context.today_work = [r for r in rows if getdate(r.date) == now and r.status != "Replaced"]
	context.upcoming = [r for r in rows if getdate(r.date) > now and r.status != "Replaced"]
	context.moved_count = sum(1 for r in rows if getdate(r.date) >= now and r.status == "Replaced")
	context.recent = list(reversed([r for r in rows if getdate(r.date) < now]))
	context.active_count = sum(1 for r in rows if r.status == "Assigned" and getdate(r.date) >= now)

	# the next job the employee actually has to do
	nxt = next((r for r in rows if r.status == "Assigned" and getdate(r.date) >= now), None)
	if nxt:
		days = (getdate(nxt.date) - now).days
		nxt.when_word = _("Today") if days == 0 else _("Tomorrow") if days == 1 else _("In {0} days").format(days)
	context.next_job = nxt

	# leave balance per leave type the employee has an allocation for
	types = frappe.get_all(
		"Leave Allocation",
		filters={"employee": employee.name, "docstatus": 1, "to_date": [">=", now], "from_date": ["<=", now]},
		pluck="leave_type",
		distinct=True,
	)
	context.balances = [(t, leave_balance(employee.name, t, now)) for t in sorted(types)]

	context.leaves = frappe.get_all(
		"Leave Application",
		filters={"employee": employee.name, "docstatus": ["<", 2]},
		fields=["name", "leave_type", "from_date", "to_date", "status", "replacement_status"],
		order_by="from_date desc",
		limit=5,
	)
	for l in context.leaves:
		l.dates = (
			format_date(l.from_date)
			if l.from_date == l.to_date
			else f"{format_date(l.from_date)} - {format_date(l.to_date)}"
		)
		l.badge = badge(l.status)
	return context
