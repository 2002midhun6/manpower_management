"""
Milestone 3 - Allocation logic.

A worker is FREE for a (date, from_time, to_time) slot when:
  1. they have no other "Assigned" Work Assignment that overlaps that time, and
  2. they are not on an approved leave that day.
(Designation is checked separately: only workers with the requested designation are listed.)
"""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, get_time, getdate

ACTIVE = "Assigned"  # only these assignments block a worker

# Service Request statuses
NOT_ACCEPTED = ("Pending Approval", "Rejected")  # AM has not accepted it: no workers can be assigned
FROZEN = ("Completed", "Cancelled", *NOT_ACCEPTED)  # status is never recalculated from assignments
DECIDERS = ("Allocation Manager", "System Manager")  # who may accept / reject a request


# ---------------------------------------------------------------- small helpers


def get_request_dates(sr):
	"""Every date the request covers, e.g. 15-Dec .. 20-Dec -> 6 dates."""
	start = getdate(sr.start_date)
	end = getdate(sr.end_date or sr.start_date)
	return [add_days(start, i) for i in range(date_diff(end, start) + 1)]


def get_busy_reason(employee, date, from_time, to_time, exclude=None):
	"""Return why the employee is NOT free, or None if they are free."""
	from_time, to_time = str(get_time(from_time)), str(get_time(to_time))

	# 1. overlapping work: existing.from < new.to AND existing.to > new.from
	filters = {
		"employee": employee,
		"date": getdate(date),
		"status": ACTIVE,
		"from_time": ["<", to_time],
		"to_time": [">", from_time],
	}
	if exclude:
		filters["name"] = ["!=", exclude]
	clash = frappe.db.get_value(
		"Work Assignment", filters, ["name", "service_request", "from_time", "to_time"], as_dict=True
	)
	if clash:
		return _("working on {0} ({1} - {2})").format(clash.service_request, clash.from_time, clash.to_time)

	# 2. approved leave
	leave = frappe.db.get_value(
		"Leave Application",
		{
			"employee": employee,
			"docstatus": 1,
			"status": "Approved",
			"from_date": ["<=", getdate(date)],
			"to_date": [">=", getdate(date)],
		},
		"name",
	)
	if leave:
		return _("on approved leave ({0})").format(leave)

	return None


def get_assigned_count_per_date(service_request, ignore=None):
	"""{date: number of active workers} for one request."""
	filters = {"service_request": service_request, "status": ACTIVE}
	if ignore:
		filters["name"] = ["!=", ignore]
	dates = frappe.get_all("Work Assignment", filters=filters, pluck="date")
	return Counter(getdate(d) for d in dates)


def update_request_status(service_request, ignore=None):
	"""Open / Partially Assigned / Assigned, based on how many workers each day has."""
	sr = frappe.db.get_value(
		"Service Request",
		service_request,
		["name", "status", "start_date", "end_date", "no_of_workers"],
		as_dict=True,
	)
	if not sr or sr.status in FROZEN:
		return

	counts = get_assigned_count_per_date(service_request, ignore=ignore)
	dates = get_request_dates(sr)

	if all(counts[d] >= sr.no_of_workers for d in dates):
		status = "Assigned"
	elif sum(counts.values()) > 0:
		status = "Partially Assigned"
	else:
		status = "Open"

	if status != sr.status:
		frappe.db.set_value("Service Request", service_request, "status", status)


# ---------------------------------------------------------------- called from the form


@frappe.whitelist()
def get_available_workers(service_request):
	"""List workers of the right designation and how many days of the request they are free."""
	sr = frappe.get_doc("Service Request", service_request)
	sr.check_permission("read")

	dates = get_request_dates(sr)
	counts = get_assigned_count_per_date(sr.name)

	# days each employee is already on THIS request
	already = Counter(
		frappe.get_all(
			"Work Assignment",
			filters={"service_request": sr.name, "status": ACTIVE},
			pluck="employee",
		)
	)

	workers = []
	employees = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": sr.designation},
		fields=["name", "employee_name"],
		order_by="employee_name",
	)
	for emp in employees:
		free_days, busy = 0, []
		for d in dates:
			reason = get_busy_reason(emp.name, d, sr.from_time, sr.to_time)
			if reason:
				busy.append(f"{frappe.format(d, 'Date')}: {reason}")
			else:
				free_days += 1
		workers.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"free_days": free_days,
				"already_days": already[emp.name],
				"busy": busy,
			}
		)

	needed = sr.no_of_workers * len(dates)
	filled = sum(min(counts[d], sr.no_of_workers) for d in dates)

	return {
		"total_days": len(dates),
		"needed_per_day": sr.no_of_workers,
		"needed_total": needed,
		"filled_total": filled,
		"workers": workers,
	}


@frappe.whitelist()
def assign_workers(service_request, employees):
	"""Create one Work Assignment per selected worker per free day (until each day is full)."""
	employees = frappe.parse_json(employees) or []
	frappe.has_permission("Work Assignment", "create", throw=True)

	sr = frappe.get_doc("Service Request", service_request)
	if sr.status == "Pending Approval":
		frappe.throw(_("Accept the request before assigning workers"))
	if sr.status in ("Completed", "Cancelled", "Rejected"):
		frappe.throw(_("Cannot assign workers to a {0} request").format(sr.status))

	dates = get_request_dates(sr)
	counts = get_assigned_count_per_date(sr.name)
	created, skipped = 0, []

	for employee in employees:
		name = frappe.db.get_value("Employee", employee, "employee_name")
		for d in dates:
			if counts[d] >= sr.no_of_workers:
				skipped.append(_("{0} on {1}: day already has enough workers").format(name, d))
				continue
			reason = get_busy_reason(employee, d, sr.from_time, sr.to_time)
			if reason:
				skipped.append(_("{0} on {1}: {2}").format(name, d, reason))
				continue

			frappe.get_doc(
				{
					"doctype": "Work Assignment",
					"service_request": sr.name,
					"employee": employee,
					"date": d,
					"from_time": sr.from_time,
					"to_time": sr.to_time,
					"status": ACTIVE,
				}
			).insert()
			counts[d] += 1
			created += 1

	return {
		"created": created,
		"skipped": skipped,
		"status": frappe.db.get_value("Service Request", sr.name, "status"),
	}


# ---------------------------------------------------------------- accept / reject a new request


def get_pending_request(service_request):
	"""The request, if the current user may decide on it and it is still waiting."""
	if not set(frappe.get_roles()).intersection(DECIDERS):
		frappe.throw(_("Only the Allocation Manager can accept or reject requests"), frappe.PermissionError)
	sr = frappe.get_doc("Service Request", service_request)
	if sr.status != "Pending Approval":
		frappe.throw(_("{0} is already {1}").format(sr.name, sr.status))
	return sr


@frappe.whitelist()
def accept_request(service_request):
	"""Pending Approval -> Open: the request can now get workers."""
	sr = get_pending_request(service_request)
	sr.db_set("status", "Open")
	sr.add_comment("Info", _("Accepted by {0}").format(frappe.session.user))
	return "Open"


@frappe.whitelist()
def reject_request(service_request, reason):
	"""Pending Approval -> Rejected, with the reason the customer will see."""
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Please give a reason for rejecting"))
	sr = get_pending_request(service_request)
	sr.db_set({"status": "Rejected", "rejection_reason": reason})
	sr.add_comment("Info", _("Rejected by {0}: {1}").format(frappe.session.user, reason))
	return "Rejected"


# ---------------------------------------------------------------- replace a worker


def get_free_same_designation(designation, date, from_time, to_time, exclude_employee=None):
	"""Active workers of this designation who are free for this slot."""
	filters = {"status": "Active", "designation": designation}
	if exclude_employee:
		filters["name"] = ["!=", exclude_employee]
	employees = frappe.get_all("Employee", filters=filters, fields=["name", "employee_name"], order_by="employee_name")
	return [e for e in employees if not get_busy_reason(e.name, date, from_time, to_time)]


def swap_worker(old, new_employee=None, remarks=None, leave_application=None):
	"""Take old.employee off this slot and (optionally) put new_employee on it.
	Used by the Replace Worker button and by the leave flow.
	Returns the new Work Assignment name, or None if nobody was put on."""
	if new_employee:
		reason = get_busy_reason(new_employee, old.date, old.from_time, old.to_time)
		if reason:
			frappe.throw(_("{0} is not free on {1}: {2}").format(new_employee, old.date, reason))

	# 1. old worker off (frees the slot, so the day is not "full" any more)
	old.status = "Replaced"
	if leave_application:
		old.leave_application = leave_application
	old.save()

	if not new_employee:
		return None

	# 2. new worker on (Work Assignment.validate re-checks everything)
	new = frappe.get_doc(
		{
			"doctype": "Work Assignment",
			"service_request": old.service_request,
			"employee": new_employee,
			"date": old.date,
			"status": ACTIVE,
			"remarks": remarks or _("Replacement for {0}").format(old.employee_name),
		}
	).insert()
	old.db_set("replaced_by", new.name)
	new.db_set("replaces", old.name)
	return new.name


def get_later_assignments(wa):
	"""Same worker, same request, later days, still active (for Daily Routines)."""
	return frappe.get_all(
		"Work Assignment",
		filters={
			"service_request": wa.service_request,
			"employee": wa.employee,
			"status": ACTIVE,
			"date": [">", wa.date],
		},
		pluck="name",
		order_by="date asc",
	)


@frappe.whitelist()
def get_replacement_candidates(work_assignment):
	wa = frappe.get_doc("Work Assignment", work_assignment)
	wa.check_permission("write")
	if wa.status != ACTIVE:
		frappe.throw(_("Only an Assigned worker can be replaced"))
	return {
		"free": get_free_same_designation(wa.designation, wa.date, wa.from_time, wa.to_time, wa.employee),
		"later_days": len(get_later_assignments(wa)),
	}


@frappe.whitelist()
def replace_assignment(work_assignment, new_employee, apply_to_later_days=0, reason=None):
	"""Replace the worker on this slot (and optionally on the later days of the same request)."""
	wa = frappe.get_doc("Work Assignment", work_assignment)
	wa.check_permission("write")
	if wa.status != ACTIVE:
		frappe.throw(_("Only an Assigned worker can be replaced"))

	new_name = frappe.db.get_value("Employee", new_employee, "employee_name")
	remarks = _("Replacement for {0}").format(wa.employee_name) + (f": {reason}" if reason else "")

	targets = [wa.name] + (get_later_assignments(wa) if int(apply_to_later_days or 0) else [])
	replaced, skipped, first_new = 0, [], None
	for name in targets:
		old = frappe.get_doc("Work Assignment", name)
		busy = get_busy_reason(new_employee, old.date, old.from_time, old.to_time)
		if busy:
			skipped.append(_("{0}: {1} {2}").format(frappe.format(old.date, "Date"), new_name, busy))
			continue
		created = swap_worker(old, new_employee, remarks)
		first_new = first_new or created
		replaced += 1

	return {"replaced": replaced, "skipped": skipped, "new_assignment": first_new}


# ---------------------------------------------------------------- replace from the Service Request form


@frappe.whitelist()
def get_request_replacement_info(service_request):
	"""Workers currently on this request + who could replace each of them."""
	sr = frappe.get_doc("Service Request", service_request)
	sr.check_permission("read")
	frappe.has_permission("Work Assignment", "write", throw=True)

	rows = frappe.get_all(
		"Work Assignment",
		filters={"service_request": sr.name, "status": ACTIVE},
		fields=["name", "employee", "employee_name", "date"],
		order_by="date asc",
	)
	by_employee = {}
	for r in rows:
		by_employee.setdefault(r.employee, {"employee": r.employee, "employee_name": r.employee_name, "dates": []})
		by_employee[r.employee]["dates"].append(r.date)

	candidates_all = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": sr.designation},
		fields=["name", "employee_name"],
		order_by="employee_name",
	)

	workers = []
	for w in by_employee.values():
		candidates = []
		for c in candidates_all:
			if c.name == w["employee"]:
				continue
			free_days = sum(
				1 for d in w["dates"] if not get_busy_reason(c.name, d, sr.from_time, sr.to_time)
			)
			if free_days:
				candidates.append({"employee": c.name, "employee_name": c.employee_name, "free_days": free_days})
		workers.append(
			{
				"employee": w["employee"],
				"employee_name": w["employee_name"],
				"days": len(w["dates"]),
				"first_date": w["dates"][0],
				"candidates": candidates,
			}
		)
	return workers


@frappe.whitelist()
def replace_on_request(service_request, old_employee, new_employee, from_date=None, reason=None):
	"""Swap old_employee for new_employee on every active day of this request (from from_date on)."""
	sr = frappe.get_doc("Service Request", service_request)
	sr.check_permission("read")
	frappe.has_permission("Work Assignment", "write", throw=True)

	filters = {"service_request": sr.name, "employee": old_employee, "status": ACTIVE}
	if from_date:
		filters["date"] = [">=", getdate(from_date)]
	targets = frappe.get_all("Work Assignment", filters=filters, pluck="name", order_by="date asc")
	if not targets:
		frappe.throw(_("No assigned days found for this worker on this request"))

	old_name = frappe.db.get_value("Employee", old_employee, "employee_name")
	new_name = frappe.db.get_value("Employee", new_employee, "employee_name")
	remarks = _("Replacement for {0}").format(old_name) + (f": {reason}" if reason else "")

	replaced, skipped = 0, []
	for name in targets:
		old = frappe.get_doc("Work Assignment", name)
		busy = get_busy_reason(new_employee, old.date, old.from_time, old.to_time)
		if busy:
			skipped.append(_("{0}: {1} {2}").format(frappe.format(old.date, "Date"), new_name, busy))
			continue
		swap_worker(old, new_employee, remarks)
		replaced += 1

	return {"replaced": replaced, "skipped": skipped}


@frappe.whitelist()
def get_day_status(service_request, date):
	"""For the Work Assignment form: how many are needed that day and who is already on it."""
	frappe.has_permission("Work Assignment", "read", throw=True)
	needed = frappe.db.get_value("Service Request", service_request, "no_of_workers") or 0
	assigned = frappe.get_all(
		"Work Assignment",
		filters={"service_request": service_request, "date": getdate(date), "status": ACTIVE},
		fields=["name", "employee", "employee_name"],
		order_by="creation asc",
	)
	return {"needed": needed, "assigned": assigned, "full": len(assigned) >= needed}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def free_employee_query(doctype, txt, searchfield, start, page_len, filters):
	"""Employee dropdown on Work Assignment: only free workers of the request's designation."""
	filters = frappe._dict(filters or {})
	if not filters.service_request or not filters.date:
		return []
	sr = frappe.db.get_value(
		"Service Request", filters.service_request, ["designation", "from_time", "to_time"], as_dict=True
	)
	if not sr:
		return []

	employees = frappe.get_all(
		"Employee",
		filters={"status": "Active", "designation": sr.designation},
		or_filters={"name": ["like", f"%{txt}%"], "employee_name": ["like", f"%{txt}%"]},
		fields=["name", "employee_name"],
		order_by="employee_name",
	)
	free = [
		(e.name, e.employee_name)
		for e in employees
		if not get_busy_reason(e.name, filters.date, sr.from_time, sr.to_time, exclude=filters.get("exclude"))
	]
	return free[int(start) : int(start) + int(page_len)]
