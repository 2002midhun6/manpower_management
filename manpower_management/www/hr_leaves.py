import frappe

from manpower_management.portal import HR, badge, date_range, leave_balance, leave_steps, setup_page

no_cache = 1

FIELDS = [
	"name", "employee", "employee_name", "leave_type", "from_date", "to_date", "total_leave_days",
	"status", "replacement_status", "clash_details", "description", "posting_date",
]


def get_context(context):
	setup_page(context, "hr-leaves", "HR Leaves", HR)

	context.pending = frappe.get_all(
		"Leave Application", filters={"docstatus": 0, "status": "Open"}, fields=FIELDS, order_by="from_date asc"
	)
	context.decided = frappe.get_all(
		"Leave Application", filters={"docstatus": 1}, fields=FIELDS, order_by="modified desc", limit=10
	)

	for l in context.pending + context.decided:
		l.when = date_range(l.from_date, l.to_date)
		l.rs = l.replacement_status or "Not Needed"
		l.rs_badge = badge(l.rs)
		l.badge = badge(l.status)
		l.has_work = l.rs in ("Pending", "AM Informed")

	for l in context.pending:
		l.designation = frappe.db.get_value("Employee", l.employee, "designation")
		l.can_approve = l.rs in ("Not Needed", "Replacement Done")
		l.can_inform = l.rs == "Pending"
		l.steps = leave_steps(l.rs)
		# balance before this leave, so HR can check the policy
		l.balance = leave_balance(l.employee, l.leave_type, l.from_date)
		l.enough = l.balance is None or l.balance >= (l.total_leave_days or 0)
		# which tab this card belongs to
		l.group = "waiting" if l.rs == "AM Informed" else "action"
		l.clash_lines = [x for x in (l.clash_details or "").split("\n") if x]

	context.stats = {
		"action": sum(1 for l in context.pending if l.group == "action"),
		"waiting": sum(1 for l in context.pending if l.group == "waiting"),
		"ready": sum(1 for l in context.pending if l.can_approve),
		"decided": len(context.decided),
	}
	return context
