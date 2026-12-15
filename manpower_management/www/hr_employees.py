"""
/hr-employees - HR adds workers (login + designation + leave policy) and sees the team.
"""

import frappe
from frappe.utils import format_date, today

from manpower_management.portal import DESIGNATIONS, HR, leave_balance, setup_page

no_cache = 1


COMMON_GENDERS = ["Male", "Female"]


def get_context(context):
	setup_page(context, "hr-employees", "Employees", HR)
	context.designations = DESIGNATIONS
	context.today = today()

	all_genders = frappe.get_all("Gender", pluck="name", order_by="name")
	context.genders = [g for g in COMMON_GENDERS if g in all_genders] + [
		g for g in all_genders if g not in COMMON_GENDERS
	]

	context.employees = frappe.get_all(
		"Employee",
		filters={"designation": ["in", DESIGNATIONS]},
		fields=["name", "employee_name", "designation", "user_id", "date_of_joining", "status", "cell_number"],
		order_by="status asc, designation asc, employee_name asc",
	)
	for e in context.employees:
		e.joined = format_date(e.date_of_joining)
		e.casual_left = leave_balance(e.name, "Casual Leave")

	context.stats = {
		d: sum(1 for e in context.employees if e.designation == d and e.status == "Active") for d in DESIGNATIONS
	}
	context.stats["total"] = sum(1 for e in context.employees if e.status == "Active")
	return context
