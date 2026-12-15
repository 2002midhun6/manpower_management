"""
Milestone 5 - helpers and actions for the HTML pages in www/.

Pages:
  /request-service   Customer (or staff on behalf of a customer)
  /allocation-board  Allocation Manager
  /hr-leaves         HR
  /my-schedule       Employee
"""

import frappe
from frappe import _
from frappe.utils import format_date, format_time

STAFF = ("Allocation Manager", "System Manager")
HR = ("HR Manager", "HR User", "System Manager")
DESIGNATIONS = ("Cleaner", "Car Washer")

NAV = [
	# (route, label, roles that see it)
	("request-service", "Request Service", ("Customer", *STAFF)),
	("allocation-board", "Allocation Board", STAFF),
	("hr-leaves", "HR Leaves", HR),
	("hr-employees", "Employees", HR),
	("my-schedule", "My Schedule", ("Employee",)),
]


# ---------------------------------------------------------------- page helpers


def setup_page(context, route, title, roles):
	"""Login + role check, then fill the common context (title, menu)."""
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to=/{route}"
		raise frappe.Redirect

	user_roles = set(frappe.get_roles())
	if not user_roles.intersection(roles):
		frappe.throw(_("You don't have access to this page"), frappe.PermissionError)

	context.no_cache = 1
	context.no_breadcrumbs = True
	context.show_sidebar = False
	context.title = _(title)
	context.active_route = route
	context.nav = [(r, _(label)) for r, label, rs in NAV if user_roles.intersection(rs)]
	context.is_desk_user = frappe.session.data.user_type == "System User"
	return user_roles


def badge(status):
	"""CSS class for a status badge, e.g. 'Partially Assigned' -> 'Partially-Assigned'."""
	return (status or "").replace(" ", "-")


def time_range(from_time, to_time):
	return f"{format_time(from_time, 'HH:mm')} - {format_time(to_time, 'HH:mm')}"


def date_range(from_date, to_date):
	if not to_date or from_date == to_date:
		return format_date(from_date)
	return f"{format_date(from_date)} - {format_date(to_date)}"


def get_portal_customer(user=None):
	"""The Customer this (website) user belongs to, via Customer > Portal Users."""
	return frappe.db.get_value(
		"Portal User", {"user": user or frappe.session.user, "parenttype": "Customer"}, "parent"
	)


# ---------------------------------------------------------------- /request-service


@frappe.whitelist()
def submit_service_request(
	designation,
	no_of_workers,
	schedule_type,
	start_date,
	end_date=None,
	from_time=None,
	to_time=None,
	remarks=None,
	customer=None,
):
	roles = set(frappe.get_roles())
	if roles.intersection(STAFF):
		if not customer:
			frappe.throw(_("Please choose the customer"))
	elif "Customer" in roles:
		customer = get_portal_customer()  # a customer can only book for themselves
		if not customer:
			frappe.throw(_("Your login is not linked to a customer. Please contact us."))
	else:
		frappe.throw(_("Not allowed"), frappe.PermissionError)

	if designation not in DESIGNATIONS:
		frappe.throw(_("Please choose Cleaner or Car Washer"))

	doc = frappe.get_doc(
		{
			"doctype": "Service Request",
			"customer": customer,
			"designation": designation,
			"no_of_workers": frappe.utils.cint(no_of_workers),
			"schedule_type": schedule_type,
			"start_date": start_date,
			"end_date": end_date or None,
			"from_time": from_time or None,
			"to_time": to_time or None,
			"remarks": remarks,
		}
	)
	# roles were checked above and the customer is fixed server-side
	doc.insert(ignore_permissions=True)
	return doc.name


# ---------------------------------------------------------------- /hr-leaves


@frappe.whitelist()
def hr_leave_action(leave_application, action):
	"""HR buttons: inform (ask AM for a replacement), approve, reject."""
	if not set(frappe.get_roles()).intersection(HR):
		frappe.throw(_("Not allowed"), frappe.PermissionError)

	if action == "inform":
		from manpower_management.leave import inform_allocation_manager

		return inform_allocation_manager(leave_application)

	if action not in ("approve", "reject"):
		frappe.throw(_("Unknown action"))

	doc = frappe.get_doc("Leave Application", leave_application)
	doc.check_permission("submit")
	if doc.docstatus != 0:
		frappe.throw(_("This leave is already {0}").format(doc.status))

	doc.status = "Approved" if action == "approve" else "Rejected"
	doc.submit()  # our validate hook still blocks approval while work is not replaced
	return doc.status


# ---------------------------------------------------------------- /hr-employees


@frappe.whitelist()
def hr_add_employee(
	first_name,
	gender,
	date_of_birth,
	date_of_joining,
	designation,
	email,
	password,
	last_name=None,
	mobile=None,
):
	"""HR adds a worker in one step: login + Employee (with designation) + leave policy.
	Everything is in one request, so if any step fails nothing is saved."""
	from frappe.utils import getdate, today, validate_email_address

	from manpower_management.setup import HOLIDAY_LIST, LEAVE_POLICY, PERIOD_FROM, PERIOD_TO

	if not set(frappe.get_roles()).intersection(HR):
		frappe.throw(_("Only HR can add employees"), frappe.PermissionError)

	# ---- check the form
	first_name = (first_name or "").strip()
	email = (email or "").strip().lower()
	if not first_name:
		frappe.throw(_("First name is required"))
	if designation not in DESIGNATIONS:
		frappe.throw(_("Please choose Cleaner or Car Washer"))
	if not frappe.db.exists("Gender", gender):
		frappe.throw(_("Please choose a gender"))
	validate_email_address(email, throw=True)
	if frappe.db.exists("User", email):
		frappe.throw(_("{0} is already used by another login").format(email))
	if len(password or "") < 8:
		frappe.throw(_("Password must be at least 8 characters"))
	dob, doj = getdate(date_of_birth), getdate(date_of_joining)
	if dob >= getdate(today()):
		frappe.throw(_("Date of birth must be in the past"))
	if doj <= dob:
		frappe.throw(_("Date of joining must be after the date of birth"))

	# ---- 1. login (only the Employee role: sees their own schedule and leaves)
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first_name,
			"last_name": last_name,
			"mobile_no": mobile,
			"send_welcome_email": 0,
			"new_password": password,
			"roles": [{"role": "Employee"}],
		}
	)
	user.insert(ignore_permissions=True)  # HR may not manage Users in general; role checked above

	# ---- 2. employee record, linked to the login
	company = frappe.defaults.get_global_default("company")
	emp = frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": first_name,
			"last_name": last_name,
			"gender": gender,
			"date_of_birth": dob,
			"date_of_joining": doj,
			"designation": designation,
			"cell_number": mobile,
			"company": company,
			"status": "Active",
			"holiday_list": HOLIDAY_LIST,
			"user_id": email,
			"create_user_permission": 1,  # the worker only sees their own records
			"leave_approver": frappe.session.user,  # this HR person approves their leave
		}
	)
	emp.insert()

	# ---- 3. leave policy -> leave balance for the current leave year
	policy = frappe.db.get_value("Leave Policy", {"title": LEAVE_POLICY, "docstatus": 1})
	period_from, period_to = getdate(PERIOD_FROM), getdate(PERIOD_TO)
	if policy and doj <= period_to:
		lpa = frappe.get_doc(
			{
				"doctype": "Leave Policy Assignment",
				"employee": emp.name,
				"leave_policy": policy,
				"effective_from": max(period_from, doj),
				"effective_to": period_to,
			}
		)
		lpa.insert()
		lpa.submit()  # HRMS creates the leave allocations on submit

	return {"employee": emp.name, "employee_name": emp.employee_name, "email": email}


@frappe.whitelist()
def am_add_customer(company_name, mobile=None, email=None, password=None):
	"""Allocation Manager adds a new customer company from the request page.
	Optional: a login (email + password) so the company can send its own requests."""
	from frappe.utils import validate_email_address

	if not set(frappe.get_roles()).intersection(STAFF):
		frappe.throw(_("Only the Allocation Manager can add companies"), frappe.PermissionError)

	# ---- check the form
	company_name = " ".join((company_name or "").split())  # trim + collapse spaces
	mobile = (mobile or "").strip() or None
	email = (email or "").strip().lower() or None
	if not company_name:
		frappe.throw(_("Company name is required"))
	if frappe.db.exists("Customer", {"customer_name": company_name}) or frappe.db.exists("Customer", company_name):
		frappe.throw(_("{0} already exists. Choose it from the list.").format(company_name))
	if email:
		validate_email_address(email, throw=True)
		if frappe.db.exists("User", email):
			frappe.throw(_("{0} is already used by another login").format(email))
		if len(password or "") < 8:
			frappe.throw(_("Password must be at least 8 characters"))

	# ---- 1. the login first (a website user: no desk), so it can be linked below
	if email:
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": company_name,
				"user_type": "Website User",
				"mobile_no": mobile,
				"send_welcome_email": 0,
				"new_password": password,
				"roles": [{"role": "Customer"}],
			}
		).insert(ignore_permissions=True)  # AM may not manage Users in general; role checked above

	# ---- 2. the customer (ERPNext makes a primary Contact from mobile / email)
	cust = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": company_name,
			"customer_type": "Company",
			"customer_group": "Commercial",
			"territory": "India",
			"mobile_no": mobile,
			"email_id": email,
			"portal_users": [{"user": email}] if email else [],
		}
	)
	cust.insert(ignore_permissions=True)  # AM has no Customer create right; only this action allows it
	return {"customer": cust.name, "email": email}


def leave_balance(employee, leave_type, on_date=None):
	"""Days of this leave type the employee still has (HRMS calculation), or None.
	Counts every approved leave in the allocation year, including future ones,
	so a leave approved for next week is already taken off the balance."""
	from hrms.hr.doctype.leave_application.leave_application import get_leave_balance_on

	try:
		return frappe.utils.flt(get_leave_balance_on(
				employee, leave_type, on_date or frappe.utils.today(),
				consider_all_leaves_in_the_allocation_period=True,
			)
		)
	except Exception:
		return None


def leave_steps(replacement_status, status="Open"):
	"""Step tracker for a leave: [(label, state)] where state is done / current / todo."""
	if status in ("Approved", "Rejected"):
		return [(_("Applied"), "done"), (_(status), "done" if status == "Approved" else "rejected")]

	if replacement_status in ("Pending", "AM Informed", "Replacement Done"):
		order = ["Pending", "AM Informed", "Replacement Done"]
		at = order.index(replacement_status)
		labels = [_("Inform AM"), _("Replacement"), _("Approve")]
		steps = [(_("Applied"), "done")]
		for i, label in enumerate(labels):
			steps.append((label, "done" if i < at else "current" if i == at else "todo"))
		return steps

	return [(_("Applied"), "done"), (_("Approve"), "current")]


# ---------------------------------------------------------------- landing page after login

# first matching role wins; System Managers (admins) keep the normal desk
HOME_BY_ROLE = [
	("Allocation Manager", "allocation-board"),
	("HR Manager", "hr-leaves"),
	("HR User", "hr-leaves"),
	("Customer", "request-service"),
	("Employee", "my-schedule"),
]


def get_home_page_for_user(user):
	"""hooks.py -> get_website_user_home_page: where each user lands after login."""
	roles = set(frappe.get_roles(user))
	if "System Manager" in roles or user == "Administrator":
		return None  # admins go to /desk as usual
	for role, page in HOME_BY_ROLE:
		if role in roles:
			return page
	return None
