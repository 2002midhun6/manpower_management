"""
/worker-schedule?employee=HR-EMP-00001&month=2026-12
One worker's work for a whole month (calendar + list). For Allocation Manager and HR.
"""

import calendar

import frappe
from frappe import _
from frappe.utils import add_months, format_date, get_first_day, get_last_day, getdate, today

from manpower_management.portal import DESIGNATIONS, HR, STAFF, badge, setup_page, time_range

no_cache = 1


def get_context(context):
	setup_page(context, "worker-schedule", "Worker Schedule", tuple(set(STAFF + HR)))
	context.can_board = bool(set(frappe.get_roles()) & set(STAFF))
	if context.can_board:
		context.active_route = "allocation-board"  # keep the board highlighted in the menu

	now = getdate(today())
	context.workers = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": ["in", DESIGNATIONS]},
		fields=["name", "employee_name", "designation"],
		order_by="designation, employee_name",
	)
	employee = frappe.form_dict.get("employee") or (context.workers[0].name if context.workers else None)
	emp = next((w for w in context.workers if w.name == employee), None)
	context.emp = emp
	if not emp:
		return context

	# which month (default: this month)
	try:
		first = get_first_day(getdate(frappe.form_dict.get("month") + "-01")) if frappe.form_dict.get("month") else get_first_day(now)
	except Exception:
		first = get_first_day(now)
	last = get_last_day(first)
	context.month = str(first)[:7]
	context.month_label = format_date(first, "MMMM yyyy")
	context.prev_month = str(add_months(first, -1))[:7]
	context.next_month = str(add_months(first, 1))[:7]
	context.this_month = str(now)[:7]

	# all work of this worker in the month
	jobs = frappe.get_all(
		"Work Assignment",
		filters={"employee": emp.name, "date": ["between", [first, last]], "status": ["!=", "Cancelled"]},
		fields=["name", "service_request", "customer", "date", "from_time", "to_time", "status", "remarks"],
		order_by="date asc, from_time asc",
	)
	for j in jobs:
		j.time = time_range(j.from_time, j.to_time)
		j.date_label = format_date(j.date, "EEE dd MMM")
		j.badge = badge(j.status)

	# leaves touching this month
	context.leaves = frappe.get_all(
		"Leave Application",
		filters={"employee": emp.name, "docstatus": ["<", 2], "from_date": ["<=", last], "to_date": [">=", first]},
		fields=["name", "leave_type", "from_date", "to_date", "status", "replacement_status"],
		order_by="from_date asc",
	)
	leave_days = {}
	for l in context.leaves:
		l.badge = badge(l.status)
		l.when = format_date(l.from_date) if l.from_date == l.to_date else f"{format_date(l.from_date)} - {format_date(l.to_date)}"
		d = max(getdate(l.from_date), first)
		while d <= min(getdate(l.to_date), last):
			# approved beats open
			if l.status == "Approved" or d not in leave_days:
				leave_days[d] = l.status
			d = frappe.utils.add_days(d, 1)

	# calendar grid: weeks (Mon..Sun) of day cells
	by_day = {}
	for j in jobs:
		if j.status != "Replaced":
			by_day.setdefault(getdate(j.date), []).append(j)

	context.weeks = []
	for week in calendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month):
		row = []
		for d in week:
			row.append(
				{
					"day": d.day,
					"in_month": d.month == first.month,
					"is_today": d == now,
					"jobs": by_day.get(d, []),
					"leave": leave_days.get(d),
				}
			)
		context.weeks.append(row)
	context.weekdays = [_(n) for n in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]

	context.jobs = jobs
	active = [j for j in jobs if j.status in ("Assigned", "Completed")]
	context.stats = {
		"jobs": len(active),
		"days": len({getdate(j.date) for j in active}),
		"leave": sum(1 for s in leave_days.values() if s == "Approved"),
		"moved": sum(1 for j in jobs if j.status == "Replaced"),
	}
	return context
