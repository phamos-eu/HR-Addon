"""Leave Application form calls to HRMS that survive an empty or unknown Employee.

The form sends whatever is in the Employee field. A pasted line break or a name
that is not an Employee made HRMS fail with "TypeError: cannot unpack non-iterable
NoneType object" in get_leave_approver. hooks.py points the HRMS browser calls
here; hr_addon's own form script calls the functions below directly.
A real Employee goes to the original function unchanged; Python code that imports the
HRMS functions directly is not affected.
"""

import frappe
from frappe.utils import cint


def existing_employee(employee):
	"""The Employee name without surrounding spaces, or None if there is no such Employee."""
	if not isinstance(employee, str):
		return None
	name = employee.strip()
	if not name or not frappe.db.exists("Employee", name):
		return None
	return name


@frappe.whitelist()
def get_leave_details(employee, date, for_salary_slip=False, leave_application=None):
	from hrms.hr.doctype.leave_application import leave_application as hrms_leave_application

	name = existing_employee(employee)
	if not name:
		return {
			"leave_allocation": {},
			"leave_approver": None,
			"lwps": frappe.get_list("Leave Type", filters={"is_lwp": 1}, pluck="name"),
		}
	return hrms_leave_application.get_leave_details(
		name, date, for_salary_slip=for_salary_slip, leave_application=leave_application
	)


@frappe.whitelist()
def get_leave_approver(employee):
	from hrms.hr.doctype.leave_application import leave_application as hrms_leave_application

	name = existing_employee(employee)
	if not name:
		return None
	return hrms_leave_application.get_leave_approver(name)


@frappe.whitelist()
def get_leave_approver_and_mandatory(employee):
	from hrms.hr.doctype.leave_application import leave_application as hrms_leave_application

	name = existing_employee(employee)
	if not name:
		mandatory = frappe.db.get_single_value(
			"HR Settings", "leave_approver_mandatory_in_leave_application"
		)
		return {"is_mandatory": 1 if mandatory else 0, "leave_approver": None}
	return hrms_leave_application.get_leave_approver_and_mandatory(name)


@frappe.whitelist()
def get_leave_balance_on(
	employee,
	leave_type,
	date,
	to_date=None,
	consider_all_leaves_in_the_allocation_period=False,
	for_consumption=False,
	leave_application=None,
):
	from hrms.hr.doctype.leave_application import leave_application as hrms_leave_application

	name = existing_employee(employee)
	if not name:
		if cint(for_consumption):
			return {"leave_balance": 0, "leave_balance_for_consumption": 0}
		return 0
	return hrms_leave_application.get_leave_balance_on(
		name,
		leave_type,
		date,
		to_date=to_date,
		consider_all_leaves_in_the_allocation_period=consider_all_leaves_in_the_allocation_period,
		for_consumption=for_consumption,
		leave_application=leave_application,
	)



@frappe.whitelist()
def get_number_of_leave_days(
	employee, leave_type, from_date, to_date, half_day=None, half_day_date=None, holiday_list=None
):
	"""The form's day count. hr_addon wraps the HRMS function to count every Half Day
	Holiday; the wrapper is not whitelisted, so the browser call has to come here."""
	from hr_addon.overrides.custom_leave_application import install_half_day_holiday_day_count
	from hrms.hr.doctype.leave_application import leave_application as hrms_leave_application

	name = existing_employee(employee)
	if not name:
		return None
	install_half_day_holiday_day_count()
	return hrms_leave_application.get_number_of_leave_days(
		name, leave_type, from_date, to_date, half_day, half_day_date, holiday_list
	)

# hr_addon's own form calls (public/js/leave_application.js calls these directly).
# Python code that imports them from custom_leave_application keeps the original functions.


def _employee_or_none(employee):
	return existing_employee(employee) if employee else employee


@frappe.whitelist()
def get_half_day_holiday_dates(from_date, to_date, employee=None, leave_type=None):
	from hr_addon.overrides import custom_leave_application

	return custom_leave_application.get_half_day_holiday_dates(
		from_date, to_date, _employee_or_none(employee), leave_type
	)


@frappe.whitelist()
def get_first_half_day_holiday(from_date, to_date, employee=None, leave_type=None):
	from hr_addon.overrides import custom_leave_application

	return custom_leave_application.get_first_half_day_holiday(
		from_date, to_date, _employee_or_none(employee), leave_type
	)


@frappe.whitelist()
def get_total_leave_days(employee, leave_type, from_date, to_date, half_day=None, half_day_date=None):
	from hr_addon.overrides import custom_leave_application

	if employee and not existing_employee(employee):
		# Only a line break or an unknown name: nothing to count yet. The form ignores None.
		return None
	return custom_leave_application.get_total_leave_days(
		employee, leave_type, from_date, to_date, half_day, half_day_date
	)
