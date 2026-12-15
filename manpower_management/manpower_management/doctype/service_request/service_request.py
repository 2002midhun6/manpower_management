import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_time, getdate, today

# Working hours used when the customer books a "Full Day"
FULL_DAY_FROM = "09:00:00"
FULL_DAY_TO = "18:00:00"


class ServiceRequest(Document):
	def before_insert(self):
		# every new request waits for the Allocation Manager to accept it
		self.status = "Pending Approval"
		self.rejection_reason = None

	def after_insert(self):
		notify_allocation_managers(self)

	def validate(self):
		self.fill_defaults()
		self.validate_workers()
		self.validate_dates()
		self.validate_times()
		self.block_schedule_change_after_assignment()
		self.block_workers_below_assigned()

	def block_workers_below_assigned(self):
		"""No. of Workers changed: can't go below what is already assigned,
		and the status (Open / Partially Assigned / Assigned) must be recalculated."""
		if self.is_new() or not self.has_value_changed("no_of_workers"):
			return
		from manpower_management.allocation import FROZEN, get_assigned_count_per_date, get_request_dates

		if self.status in FROZEN:  # not accepted yet / rejected / finished: keep the status as it is
			return

		counts = get_assigned_count_per_date(self.name)
		most = max(counts.values(), default=0)
		if self.no_of_workers < most:
			frappe.throw(
				_("{0} worker(s) are already assigned on a day. Remove or replace them before lowering to {1}.").format(
					most, self.no_of_workers
				)
			)

		if all(counts[d] >= self.no_of_workers for d in get_request_dates(self)):
			self.status = "Assigned"
		elif counts:
			self.status = "Partially Assigned"
		else:
			self.status = "Open"

	def fill_defaults(self):
		"""Make every request look the same: a date range + a time range.
		This keeps the allocation logic (Milestone 3) simple."""
		if self.schedule_type == "Full Day":
			self.from_time = FULL_DAY_FROM
			self.to_time = FULL_DAY_TO

		if self.schedule_type in ("Full Day", "Time Slot"):
			self.end_date = self.start_date  # single-day request

	def validate_workers(self):
		if (self.no_of_workers or 0) < 1:
			frappe.throw(_("No. of Workers must be at least 1"))

	def validate_dates(self):
		if self.is_new() and getdate(self.start_date) < getdate(today()):
			frappe.throw(_("Start Date cannot be in the past"))

		if not self.end_date:
			frappe.throw(_("End Date is required for Daily Routine"))

		if getdate(self.end_date) < getdate(self.start_date):
			frappe.throw(_("End Date cannot be before Start Date"))

	def validate_times(self):
		if get_time(self.from_time) >= get_time(self.to_time):
			frappe.throw(_("From Time must be before To Time"))

	def block_schedule_change_after_assignment(self):
		"""Once workers are assigned, changing date/time/designation would make those assignments wrong."""
		if self.is_new():
			return
		locked = ("designation", "schedule_type", "start_date", "end_date", "from_time", "to_time")
		if not any(self.has_value_changed(f) for f in locked):
			return
		if frappe.db.exists("Work Assignment", {"service_request": self.name, "status": "Assigned"}):
			frappe.throw(
				_("Workers are already assigned. Remove the Work Assignments before changing the schedule.")
			)


def notify_allocation_managers(sr):
	"""Bell notification: a new request is waiting to be accepted or rejected."""
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	from manpower_management.leave import users_with_role

	users = users_with_role("Allocation Manager")
	if not users:
		return
	enqueue_create_notification(
		users,
		{
			"type": "Alert",
			"document_type": "Service Request",
			"document_name": sr.name,
			"subject": _("New request {0}: {1} x {2} for {3} - accept or reject").format(
				sr.name, sr.no_of_workers, sr.designation, sr.customer
			),
			"from_user": frappe.session.user,
		},
	)
