import frappe
from frappe.utils import add_days, date_diff, format_date, getdate, today

from manpower_management.allocation import (
	get_assigned_count_per_date,
	get_available_workers,
	get_busy_reason,
	get_request_dates,
)
from manpower_management.leave import get_replacement_options
from manpower_management.portal import DESIGNATIONS, STAFF, badge, date_range, setup_page, time_range

no_cache = 1
ROSTER_DAYS = 7


def urgency(start, end, now):
	"""Small tag that tells the manager how soon the work starts."""
	days = date_diff(start, now)
	if getdate(start) <= now <= getdate(end):
		return "Started" if days < 0 else "Today", "urgent"
	if days == 1:
		return "Tomorrow", "urgent"
	if days <= 3:
		return f"In {days} days", "soon"
	return f"In {days} days", ""


def today_state(employee, day):
	"""work / leave / free for one worker on one day (used when the roster shows another week)."""
	if frappe.db.exists(
		"Leave Application",
		{"employee": employee, "docstatus": 1, "status": "Approved", "from_date": ["<=", day], "to_date": [">=", day]},
	):
		return "leave"
	if frappe.db.exists("Work Assignment", {"employee": employee, "date": day, "status": "Assigned"}):
		return "work"
	return "free"


def get_context(context):
	setup_page(context, "allocation-board", "Allocation Board", STAFF)
	now = getdate(today())
	context.today_label = format_date(now, "EEEE, dd MMM yyyy")
	context.designations = DESIGNATIONS

	# ---------------------------------------------------------------- 0. new requests to accept / reject
	context.new_requests = frappe.get_all(
		"Service Request",
		filters={"status": "Pending Approval"},
		fields=[
			"name", "customer", "designation", "no_of_workers", "schedule_type",
			"start_date", "end_date", "from_time", "to_time", "remarks", "creation",
		],
		order_by="start_date asc",
	)
	for r in context.new_requests:
		r.when = date_range(r.start_date, r.end_date)
		r.hours = time_range(r.from_time, r.to_time)
		r.urgency, r.urgency_class = urgency(r.start_date, r.end_date, now)
		# helps the decision: how many workers of this type are free on every day of it
		dates = get_request_dates(r)
		team = frappe.get_all("Employee", filters={"status": "Active", "designation": r.designation}, pluck="name")
		r.team = len(team)
		r.free_all_days = sum(
			1 for e in team if not any(get_busy_reason(e, d, r.from_time, r.to_time) for d in dates)
		)
		r.enough = r.free_all_days >= r.no_of_workers

	# ---------------------------------------------------------------- 1. leaves needing a replacement
	context.leaves = []
	for l in frappe.get_all(
		"Leave Application",
		filters={"docstatus": 0, "replacement_status": ["in", ["Pending", "AM Informed"]]},
		fields=["name", "employee", "employee_name", "from_date", "to_date", "replacement_status"],
		order_by="from_date asc",
	):
		l.when = date_range(l.from_date, l.to_date)
		l.badge = badge(l.replacement_status)
		l.designation = frappe.db.get_value("Employee", l.employee, "designation")
		l.slots = get_replacement_options(l.name)  # [{assignment, label, free: [...]}]
		context.leaves.append(l)

	# ---------------------------------------------------------------- 2. requests that still need workers
	context.open_requests = []
	for r in frappe.get_all(
		"Service Request",
		filters={"status": ["in", ["Open", "Partially Assigned"]], "end_date": [">=", now]},
		fields=[
			"name", "customer", "designation", "no_of_workers", "schedule_type",
			"start_date", "end_date", "from_time", "to_time", "status",
		],
		order_by="start_date asc",
	):
		info = get_available_workers(r.name)
		counts = get_assigned_count_per_date(r.name)
		r.when = date_range(r.start_date, r.end_date)
		r.hours = time_range(r.from_time, r.to_time)
		r.badge = badge(r.status)
		r.urgency, r.urgency_class = urgency(r.start_date, r.end_date, now)
		r.filled, r.needed, r.days = info["filled_total"], info["needed_total"], info["total_days"]
		r.percent = int(100 * r.filled / r.needed) if r.needed else 0
		# most workers that can still be added on the emptiest day
		r.slots_left = r.no_of_workers - min((counts[d] for d in get_request_dates(r)), default=0)
		r.free = sorted([w for w in info["workers"] if w["free_days"] > 0], key=lambda w: -w["free_days"])
		r.busy = [w for w in info["workers"] if w["free_days"] == 0]
		context.open_requests.append(r)

	# ---------------------------------------------------------------- 3. 7-day roster
	# ?start=YYYY-MM-DD moves the roster week; default is today
	try:
		start = getdate(frappe.form_dict.get("start") or now)
	except Exception:
		start = now
	days = [add_days(start, i) for i in range(ROSTER_DAYS)]
	context.week_label = f"{format_date(days[0], 'dd MMM')} - {format_date(days[-1], 'dd MMM yyyy')}"
	context.prev_start = str(add_days(start, -ROSTER_DAYS))
	context.next_start = str(add_days(start, ROSTER_DAYS))
	context.is_this_week = start == now
	context.roster_days = [
		{"label": format_date(d, "EEE"), "num": format_date(d, "dd MMM"), "is_today": d == now} for d in days
	]

	work = {}
	for w in frappe.get_all(
		"Work Assignment",
		filters={"date": ["between", [days[0], days[-1]]], "status": "Assigned"},
		fields=["name", "employee", "customer", "date", "from_time", "to_time"],
		order_by="from_time asc",
	):
		work.setdefault((w.employee, getdate(w.date)), []).append(
			{"name": w.name, "customer": w.customer, "time": time_range(w.from_time, w.to_time)}
		)

	leave_days = set()
	for l in frappe.get_all(
		"Leave Application",
		filters={
			"docstatus": 1,
			"status": "Approved",
			"from_date": ["<=", days[-1]],
			"to_date": [">=", days[0]],
		},
		fields=["employee", "from_date", "to_date"],
	):
		for d in days:
			if getdate(l.from_date) <= d <= getdate(l.to_date):
				leave_days.add((l.employee, d))

	context.roster = []
	working_today = free_today = 0
	for e in frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": ["in", DESIGNATIONS]},
		fields=["name", "employee_name", "designation"],
		order_by="designation, employee_name",
	):
		cells = []
		for d in days:
			if (e.name, d) in leave_days:
				cells.append({"state": "leave", "jobs": []})
			else:
				jobs = work.get((e.name, d), [])
				cells.append({"state": "work" if jobs else "free", "jobs": jobs})
		# "today" counters are always about today, even when browsing another week
		state_today = (
			"leave" if (e.name, now) in leave_days
			else "work" if work.get((e.name, now)) else "free"
		) if days[0] <= now <= days[-1] else today_state(e.name, now)
		if state_today == "work":
			working_today += 1
		elif state_today == "free":
			free_today += 1
		e.cells = cells
		context.roster.append(e)

	context.stats = {
		"review": len(context.new_requests),
		"leaves": len(context.leaves),
		"open": len(context.open_requests),
		"working": working_today,
		"free": free_today,
	}
	return context
