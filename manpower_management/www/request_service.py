import frappe
from frappe.utils import getdate

from manpower_management.portal import (
	DESIGNATIONS,
	STAFF,
	badge,
	date_range,
	get_portal_customer,
	setup_page,
	time_range,
)

no_cache = 1


def get_context(context):
	roles = setup_page(context, "request-service", "Request Service", ("Customer", *STAFF))

	context.is_staff = bool(roles.intersection(STAFF))
	context.designations = DESIGNATIONS
	context.today = frappe.utils.today()

	if context.is_staff:
		context.customers = frappe.get_all("Customer", filters={"disabled": 0}, pluck="name", order_by="name")
		filters = {}
	else:
		context.customer = get_portal_customer()
		filters = {"customer": context.customer or "-"}

	context.requests = frappe.get_all(
		"Service Request",
		filters=filters,
		fields=[
			"name", "customer", "designation", "no_of_workers", "schedule_type",
			"start_date", "end_date", "from_time", "to_time", "status", "rejection_reason",
		],
		order_by="creation desc",
		limit=15,
	)
	for r in context.requests:
		r.when = date_range(r.start_date, r.end_date)
		r.hours = time_range(r.from_time, r.to_time)
		r.badge = badge(r.status)
		names = frappe.get_all(
			"Work Assignment",
			filters={"service_request": r.name, "status": "Assigned"},
			pluck="employee_name",
		)
		r.workers = sorted(set(names))
		days = (getdate(r.end_date) - getdate(r.start_date)).days + 1
		needed = (r.no_of_workers or 0) * days
		r.percent = min(100, int(100 * len(names) / needed)) if needed else 0
	return context
