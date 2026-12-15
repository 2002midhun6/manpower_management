import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_time, getdate

from manpower_management.allocation import NOT_ACCEPTED, get_busy_reason, update_request_status


class WorkAssignment(Document):
	def before_validate(self):
		"""Time always comes from the Service Request; date defaults to its start date."""
		if not self.service_request:
			return
		sr = frappe.db.get_value(
			"Service Request", self.service_request, ["start_date", "from_time", "to_time"], as_dict=True
		)
		self.from_time = sr.from_time
		self.to_time = sr.to_time
		if not self.date:
			self.date = sr.start_date

	def validate(self):
		self.validate_time()
		self.validate_designation()
		self.validate_within_request()
		if self.status == "Assigned":
			self.validate_request_accepted()
			self.validate_employee_is_free()
			self.validate_replaces()
			self.validate_day_not_full()

	def after_insert(self):
		# saved with "Replacing" filled -> take the old worker off this slot
		if self.replaces and frappe.db.get_value("Work Assignment", self.replaces, "status") == "Assigned":
			old = frappe.get_doc("Work Assignment", self.replaces)
			old.status = "Replaced"
			old.replaced_by = self.name
			old.save()

	def on_update(self):
		update_request_status(self.service_request)

	def on_trash(self):
		# recount without this (deleted) assignment
		update_request_status(self.service_request, ignore=self.name)

	def validate_request_accepted(self):
		"""Workers can only be put on a request the Allocation Manager has accepted."""
		status = frappe.db.get_value("Service Request", self.service_request, "status")
		if status in NOT_ACCEPTED:
			frappe.throw(
				_("{0} is {1}. Accept it before assigning workers.").format(self.service_request, status)
				if status == "Pending Approval"
				else _("{0} was rejected. No workers can be assigned.").format(self.service_request)
			)

	def validate_time(self):
		if get_time(self.from_time) >= get_time(self.to_time):
			frappe.throw(_("From Time must be before To Time"))

	def validate_designation(self):
		emp_designation = frappe.db.get_value("Employee", self.employee, "designation")
		if emp_designation != self.designation:
			frappe.throw(
				_("{0} is a {1}, but this request needs a {2}").format(
					self.employee_name, emp_designation or "-", self.designation
				)
			)

	def validate_within_request(self):
		start, end = frappe.db.get_value("Service Request", self.service_request, ["start_date", "end_date"])
		if not (getdate(start) <= getdate(self.date) <= getdate(end)):
			frappe.throw(_("Date must be between {0} and {1}").format(start, end))

	def validate_replaces(self):
		"""'Replacing' must be an active worker on the same request and day."""
		if not self.replaces or not self.is_new():
			return
		old = frappe.db.get_value(
			"Work Assignment", self.replaces, ["service_request", "date", "status", "employee_name"], as_dict=True
		)
		if not old or old.service_request != self.service_request or getdate(old.date) != getdate(self.date):
			frappe.throw(_("'Replacing' must be a worker on {0} on the same date").format(self.service_request))
		if old.status != "Assigned":
			frappe.throw(_("{0} is already {1} on that day").format(old.employee_name, old.status))
		if not self.remarks:
			self.remarks = _("Replacement for {0}").format(old.employee_name)

	def validate_day_not_full(self):
		"""Don't put more workers on a day than the request asked for."""
		needed = frappe.db.get_value("Service Request", self.service_request, "no_of_workers")
		exclude = [self.name or ""]
		if self.replaces and self.is_new():
			exclude.append(self.replaces)  # that worker is leaving, so their place is free
		already = frappe.db.count(
			"Work Assignment",
			{
				"service_request": self.service_request,
				"date": self.date,
				"status": "Assigned",
				"name": ["not in", exclude],
			},
		)
		if already >= needed:
			frappe.throw(
				_(
					"{0} already has {1} of {2} worker(s) on {3}. "
					"To swap a worker, choose who you are replacing in the 'Replacing' field."
				).format(self.service_request, already, needed, frappe.format(self.date, "Date"))
			)

	def validate_employee_is_free(self):
		reason = get_busy_reason(self.employee, self.date, self.from_time, self.to_time, exclude=self.name)
		if reason:
			frappe.throw(_("{0} is not free on {1}: {2}").format(self.employee_name, self.date, reason))
