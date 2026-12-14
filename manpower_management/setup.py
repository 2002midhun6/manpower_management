"""
Milestone 1 - Basic setup (masters + sample data).

Run once (safe to run again, it skips anything that already exists):
    bench --site manpower.localhost execute manpower_management.setup.setup_masters
"""

import frappe

# Leave period = the company's fiscal year (created by the setup wizard)
PERIOD_FROM = "2026-04-01"
PERIOD_TO = "2027-03-31"

HOLIDAY_LIST = "Manpower Holidays"
LEAVE_POLICY = "Standard Leave Policy"

DESIGNATIONS = ["Cleaner", "Car Washer"]

SAMPLE_EMPLOYEES = [
	# (first name, designation, gender)
	("Arun", "Cleaner", "Male"),
	("Meera", "Cleaner", "Female"),
	("Rahul", "Cleaner", "Male"),
	("Vijay", "Car Washer", "Male"),
	("Anjali", "Car Washer", "Female"),
	("Suresh", "Car Washer", "Male"),
]

SAMPLE_CUSTOMERS = ["ABC Offices", "City Car Park"]

LEAVES_PER_YEAR = {"Casual Leave": 12, "Sick Leave": 6}


def setup_masters():
	company = frappe.defaults.get_global_default("company") or frappe.get_all("Company", pluck="name")[0]

	create_role("Allocation Manager")
	for d in DESIGNATIONS:
		create_designation(d)
	create_holiday_list(company)
	create_leave_policy()
	for first_name, designation, gender in SAMPLE_EMPLOYEES:
		employee = create_employee(first_name, designation, gender, company)
		assign_leave_policy(employee)
	for c in SAMPLE_CUSTOMERS:
		create_customer(c)

	frappe.db.commit()
	print("Milestone 1 setup done.")


# ---------------------------------------------------------------- helpers


def create_role(role_name):
	if frappe.db.exists("Role", role_name):
		return
	frappe.get_doc({"doctype": "Role", "role_name": role_name, "desk_access": 1}).insert()
	print(f"Role created: {role_name}")


def create_designation(name):
	if frappe.db.exists("Designation", name):
		return
	frappe.get_doc({"doctype": "Designation", "designation_name": name}).insert()
	print(f"Designation created: {name}")


def create_holiday_list(company):
	if not frappe.db.exists("Holiday List", HOLIDAY_LIST):
		hl = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": HOLIDAY_LIST,
				"from_date": PERIOD_FROM,
				"to_date": PERIOD_TO,
				"weekly_off": "Sunday",
			}
		)
		hl.get_weekly_off_dates()  # adds every Sunday as a holiday
		hl.insert()
		print(f"Holiday List created: {HOLIDAY_LIST}")

	# make it the company default so leave days skip Sundays
	frappe.db.set_value("Company", company, "default_holiday_list", HOLIDAY_LIST)

	# HRMS (v16) reads holidays from a "Holiday List Assignment", not from the Company/Employee field.
	# One assignment for the whole company covers every employee.
	if not frappe.db.exists(
		"Holiday List Assignment", {"assigned_to": company, "holiday_list": HOLIDAY_LIST, "docstatus": 1}
	):
		hla = frappe.get_doc(
			{
				"doctype": "Holiday List Assignment",
				"applicable_for": "Company",
				"assigned_to": company,
				"holiday_list": HOLIDAY_LIST,
				"from_date": PERIOD_FROM,
			}
		)
		hla.insert()
		hla.submit()
		print(f"Holiday List Assignment created: {HOLIDAY_LIST} -> {company}")


def create_leave_policy():
	if frappe.db.exists("Leave Policy", {"title": LEAVE_POLICY, "docstatus": 1}):
		return
	policy = frappe.get_doc(
		{
			"doctype": "Leave Policy",
			"title": LEAVE_POLICY,
			"leave_policy_details": [
				{"leave_type": lt, "annual_allocation": days} for lt, days in LEAVES_PER_YEAR.items()
			],
		}
	)
	policy.insert()
	policy.submit()
	print(f"Leave Policy created: {LEAVE_POLICY}")


def create_employee(first_name, designation, gender, company):
	existing = frappe.db.get_value("Employee", {"first_name": first_name, "designation": designation})
	if existing:
		return existing
	emp = frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": first_name,
			"designation": designation,
			"gender": gender,
			"date_of_birth": "1995-01-01",
			"date_of_joining": "2026-01-01",  # before the leave period -> full leave balance
			"company": company,
			"status": "Active",
			"holiday_list": HOLIDAY_LIST,
		}
	)
	emp.insert()
	print(f"Employee created: {emp.name} - {first_name} ({designation})")
	return emp.name


def assign_leave_policy(employee):
	if frappe.db.exists("Leave Policy Assignment", {"employee": employee, "docstatus": 1}):
		return
	policy = frappe.db.get_value("Leave Policy", {"title": LEAVE_POLICY, "docstatus": 1})
	lpa = frappe.get_doc(
		{
			"doctype": "Leave Policy Assignment",
			"employee": employee,
			"leave_policy": policy,
			"effective_from": PERIOD_FROM,
			"effective_to": PERIOD_TO,
		}
	)
	lpa.insert()
	lpa.submit()  # on submit HRMS creates the Leave Allocations (the leave balance)


def create_customer(name):
	if frappe.db.exists("Customer", name):
		return
	frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_type": "Company",
			"customer_group": "Commercial",
			"territory": "India",
		}
	).insert()
	print(f"Customer created: {name}")

# ---------------------------------------------------------------- test users (one per role)
#
# Run:  bench --site manpower.localhost execute manpower_management.setup.setup_users
# Safe to run again. For TESTING only - change the password before real use.

TEST_PASSWORD = "Manpower@123"

STAFF_USERS = [
	# (email, first name, roles)
	("allocation@loom.test", "Allocation Manager", ["Allocation Manager"]),
	("hr@loom.test", "HR Manager", ["HR Manager", "HR User", "Leave Approver"]),
]


def setup_users():
	for email, first_name, roles in STAFF_USERS:
		create_user(email, first_name, roles)

	# one login per sample employee, e.g. arun@loom.test -> Employee "Arun"
	for first_name, designation, _gender in SAMPLE_EMPLOYEES:
		employee = frappe.db.get_value("Employee", {"first_name": first_name, "designation": designation})
		if not employee:
			continue
		email = f"{first_name.lower()}@loom.test"
		create_user(email, first_name, ["Employee"])
		link_employee_to_user(employee, email)

	# customer logins (website users, no desk) -> they use /request-service
	for email, customer in CUSTOMER_USERS:
		create_customer_user(email, customer)

	frappe.db.commit()
	print(f"Users ready. Password for all test users: {TEST_PASSWORD}")


CUSTOMER_USERS = [
	# (email, customer)
	("abc@loom.test", "ABC Offices"),
	("citycarpark@loom.test", "City Car Park"),
]


def create_customer_user(email, customer):
	if not frappe.db.exists("Customer", customer):
		return
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": customer,
				"user_type": "Website User",
				"send_welcome_email": 0,
				"new_password": TEST_PASSWORD,
			}
		).insert(ignore_permissions=True)
		print(f"Customer user created: {email}")
	frappe.get_doc("User", email).add_roles("Customer")

	# link the login to the customer (Customer > Portal Users)
	cust = frappe.get_doc("Customer", customer)
	if not any(p.user == email for p in cust.get("portal_users", [])):
		cust.append("portal_users", {"user": email})
		cust.save(ignore_permissions=True)
		print(f"{email} linked to customer {customer}")


def create_user(email, first_name, roles):
	if not frappe.db.exists("User", email):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"user_type": "System User",
				"send_welcome_email": 0,
				"new_password": TEST_PASSWORD,
			}
		)
		user.insert(ignore_permissions=True)
		print(f"User created: {email}")
	user = frappe.get_doc("User", email)
	user.add_roles(*roles)  # skips roles the user already has


def link_employee_to_user(employee, email):
	emp = frappe.get_doc("Employee", employee)
	changed = False
	if emp.user_id != email:
		emp.user_id = email
		emp.create_user_permission = 1  # employee only sees their own records
		changed = True
	if emp.leave_approver != "hr@loom.test":
		emp.leave_approver = "hr@loom.test"  # leave requests go to HR
		changed = True
	if changed:
		emp.save(ignore_permissions=True)
		print(f"Employee {employee} linked to {email}")
