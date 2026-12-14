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
