import frappe
from frappe import _
from frappe.utils import cint, flt, getdate
from erpnext.buying.doctype.supplier_scorecard.supplier_scorecard import daterange
from hrms.hr.doctype.leave_application.leave_application import LeaveApplication
from hrms.hr.utils import get_holiday_dates_for_employee


@frappe.whitelist()
def get_half_day_holiday_dates(from_date, to_date, employee=None, leave_type=None):
	"""Half Day Holidays in the leave range that are not already full holidays."""
	if not from_date or not to_date:
		return []

	rows = frappe.get_all(
		"Half Day Holidays",
		filters={
			"parent": "HR Addon Settings",
			"parenttype": "HR Addon Settings",
			"parentfield": "half_day_holidays",
			"holiday_date": ["between", [getdate(from_date), getdate(to_date)]],
		},
		pluck="holiday_date",
	)
	dates = [getdate(d) for d in rows if d]
	if employee and leave_type and not frappe.db.get_value("Leave Type", leave_type, "include_holiday"):
		full_holidays = {getdate(d) for d in get_holiday_dates_for_employee(employee, from_date, to_date)}
		dates = [d for d in dates if d not in full_holidays]
	return sorted(dates)


def configured_half_day_holiday_dates():
	"""Every Half Day Holiday from HR Addon Settings."""
	rows = frappe.get_all(
		"Half Day Holidays",
		filters={
			"parent": "HR Addon Settings",
			"parenttype": "HR Addon Settings",
			"parentfield": "half_day_holidays",
		},
		pluck="holiday_date",
	)
	return {getdate(d) for d in rows if d}


def leave_day_is_half(day, half_day=0, half_day_date=None, single_day=False, half_day_holidays=None):
	"""True when this leave day is a half day.

	Half Day Date counts, and so does every other Half Day Holiday in the leave.
	A one-day leave marked half day counts even when Half Day Date is empty.
	"""
	day = getdate(day)
	if half_day_holidays and day in {getdate(d) for d in half_day_holidays}:
		return True
	if not cint(half_day):
		return False
	if half_day_date:
		return getdate(half_day_date) == day
	return bool(single_day)


def _with_half_day_holidays(original):
	"""Count every Half Day Holiday. Used Leaves recalculates through this HRMS function."""

	def get_number_of_leave_days(
		employee, leave_type, from_date, to_date, half_day=None, half_day_date=None, holiday_list=None
	):
		days = original(
			employee, leave_type, from_date, to_date, half_day, half_day_date, holiday_list
		)
		return reduce_leave_days_for_half_day_holidays(
			days, employee, leave_type, from_date, to_date, half_day, half_day_date
		)

	get_number_of_leave_days._counts_half_day_holidays = True
	return get_number_of_leave_days


def install_half_day_holiday_day_count():
	"""Wrap the HRMS day count so every Half Day Holiday counts as 0.5.

	HRMS calls this function when it writes the ledger and when it recounts Used Leaves.
	A patch made only when this module is imported is missing in a worker that never
	loaded it, so hooks.py also runs this before every request and background job.
	"""
	import hrms.hr.doctype.leave_application.leave_application as leave_application

	current = leave_application.get_number_of_leave_days
	if getattr(current, "_counts_half_day_holidays", False):
		return
	leave_application.get_number_of_leave_days = _with_half_day_holidays(current)


@frappe.whitelist()
def get_total_leave_days(employee, leave_type, from_date, to_date, half_day=None, half_day_date=None):
	"""HRMS leave days, then 0.5 for each other Half Day Holiday."""
	from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

	days = get_number_of_leave_days(employee, leave_type, from_date, to_date, half_day, half_day_date)
	if getattr(get_number_of_leave_days, "_counts_half_day_holidays", False) is True:
		return days
	return reduce_leave_days_for_half_day_holidays(
		days, employee, leave_type, from_date, to_date, half_day, half_day_date
	)


@frappe.whitelist()
def get_first_half_day_holiday(from_date, to_date, employee=None, leave_type=None):
	"""Earliest Half Day Holiday in the leave range, for the Half Day Date field."""
	dates = get_half_day_holiday_dates(from_date, to_date, employee, leave_type)
	return dates[0] if dates else None


@frappe.whitelist()
def get_half_day_holiday_in_leave(from_date, to_date, employee=None, leave_type=None):
	"""Same as get_first_half_day_holiday. Kept so an already open form can call it."""
	return get_first_half_day_holiday(from_date, to_date, employee, leave_type)


def reduce_leave_days_for_half_day_holidays(
	number_of_days, employee, leave_type, from_date, to_date, half_day=None, half_day_date=None
):
	"""Count each Half Day Holiday as 0.5. Skip a date HRMS already counted as a half day."""
	dates = get_half_day_holiday_dates(from_date, to_date, employee, leave_type)
	if cint(half_day) and from_date and to_date:
		if getdate(from_date) == getdate(to_date):
			already_half = getdate(from_date)
		elif half_day_date:
			already_half = getdate(half_day_date)
		else:
			already_half = None
		if already_half:
			dates = [d for d in dates if d != already_half]
	if not dates:
		return number_of_days

	adjusted = flt(number_of_days) - (0.5 * len(dates))
	if adjusted < 0:
		adjusted = 0
	if adjusted == int(adjusted):
		return int(adjusted)
	return adjusted


class HrAddonLeaveApplication(LeaveApplication):
	def validate(self):
		from hr_addon.hr_addon.kurzarbeit import is_kurzarbeit_leave_type

		# Kurzarbeit is not a half-day leave. A half-day holiday in the range
		# still halves that day's contractual target on the Workday.
		if not is_kurzarbeit_leave_type(self.leave_type):
			self.set_first_half_day_holiday()
		super().validate()

	def validate_attendance(self):
		"""Kurzarbeit is applied after Workdays exist, so Present attendance must not block it."""
		from hr_addon.hr_addon.kurzarbeit import is_kurzarbeit_leave_type

		if is_kurzarbeit_leave_type(self.leave_type):
			return
		super().validate_attendance()

	def validate_balance_leaves(self):
		"""Check the balance against Total Leave Days, including every half-day holiday."""
		from hrms.hr.doctype.leave_application.leave_application import get_leave_balance_on, is_lwp

		precision = cint(frappe.db.get_single_value("System Settings", "float_precision")) or 2

		if self.from_date and self.to_date:
			self.total_leave_days = get_total_leave_days(
				self.employee,
				self.leave_type,
				self.from_date,
				self.to_date,
				self.half_day,
				self.half_day_date,
			)

			if self.total_leave_days <= 0:
				frappe.throw(
					_(
						"The day(s) on which you are applying for leave are holidays. You need not apply for leave."
					)
				)

			if not is_lwp(self.leave_type):
				leave_balance = get_leave_balance_on(
					self.employee,
					self.leave_type,
					self.from_date,
					self.to_date,
					consider_all_leaves_in_the_allocation_period=True,
					for_consumption=True,
				)
				leave_balance_for_consumption = flt(
					leave_balance.get("leave_balance_for_consumption"), precision
				)
				if self.status != "Rejected" and (
					leave_balance_for_consumption < self.total_leave_days
					or not leave_balance_for_consumption
				):
					self.show_insufficient_balance_message(leave_balance_for_consumption)

	def create_leave_ledger_entry(self, submit=True):
		"""Write the ledger with every Half Day Holiday counted.

		With a carry-forward expiry or two allocations, HRMS counts the ledger days
		again instead of using Total Leave Days. Unwrapped, that count halves only
		Half Day Date, so 24.12-31.12 was written as -4.5 while the leave is 4.
		"""
		install_half_day_holiday_day_count()
		super().create_leave_ledger_entry(submit)

	def set_first_half_day_holiday(self):
		"""Store the first Half Day Holiday in Half Day Date. Other half days stay in the day count."""
		first = get_first_half_day_holiday(
			self.from_date, self.to_date, self.employee, self.leave_type
		)
		if not first:
			return
		self.half_day = 1
		self.half_day_date = first

	def _leave_type_deducts_from_ot_ledger(self):
		lt = getattr(self, "leave_type", None)
		if not lt:
			return False
		return bool(
			frappe.db.get_value("Leave Type", lt, "custom_is_deducted_from_overtime_ledger")
		)

	def _reconcile_ot_leave_attendance_name(self, date, attendance_name):
		"""Amend/cancel flow cancels Attendance (docstatus 2); core update_attendance only
		looks for docstatus != 2, so submit of amended LA inserts a duplicate row.

		For OT-deduct leave: prefer reviving the cancelled row and cancelling any stray
		submitted duplicate for the same day, then update that single Attendance.
		"""
		if not self._leave_type_deducts_from_ot_ledger():
			return attendance_name

		cancelled_rows = frappe.db.sql(
			"""
			select name from `tabAttendance`
			where employee = %(employee)s and attendance_date = %(d)s and docstatus = 2
				and status in ('On Leave', 'Half Day')
			order by modified desc
			limit 1
			""",
			{"employee": self.employee, "d": date},
		)
		cancelled_name = cancelled_rows[0][0] if cancelled_rows else None

		if cancelled_name and attendance_name and attendance_name != cancelled_name:
			frappe.db.set_value(
				"Attendance",
				cancelled_name,
				"docstatus",
				1,
				update_modified=True,
			)
			try:
				dup = frappe.get_doc("Attendance", attendance_name)
				dup.flags.ignore_permissions = True
				if dup.docstatus == 1:
					dup.cancel()
			except Exception as e:
				frappe.log_error(
					title="Leave amend: cancel duplicate attendance",
					message=f"{attendance_name}: {e}",
				)
			return cancelled_name

		if cancelled_name and not attendance_name:
			frappe.db.set_value(
				"Attendance",
				cancelled_name,
				"docstatus",
				1,
				update_modified=True,
			)
			return cancelled_name

		return attendance_name

	def update_attendance(self):
		if self.status != "Approved":
			return

		holiday_dates = []
		if not frappe.db.get_value("Leave Type", self.leave_type, "include_holiday"):
			holiday_dates = get_holiday_dates_for_employee(self.employee, self.from_date, self.to_date)

		for dt in daterange(getdate(self.from_date), getdate(self.to_date)):
			date = dt.strftime("%Y-%m-%d")
			attendance_name = frappe.db.exists(
				"Attendance",
				dict(
					employee=self.employee,
					attendance_date=date,
					docstatus=("!=", 2),
				),
			)
			if self._leave_type_deducts_from_ot_ledger():
				attendance_name = self._reconcile_ot_leave_attendance_name(date, attendance_name)

			if date in holiday_dates:
				if attendance_name:
					attendance = frappe.get_doc("Attendance", attendance_name)
					attendance.flags.ignore_permissions = True
					if attendance.docstatus == 1:
						attendance.cancel()
					frappe.delete_doc("Attendance", attendance_name, force=1)
				continue

			self.create_or_update_attendance(attendance_name, date)

	def cancel_attendance(self):
		"""
		Cancel leave-linked Attendance via Document.cancel() so server hooks run
		(e.g. Overtime Ledger reversal on Attendance on_cancel).

		HRMS core uses frappe.db.set_value(..., docstatus, 2), which bypasses
		Attendance.cancel() and leaves OLE rows active.
		"""
		if self.docstatus != 2:
			return

		attendance_rows = frappe.db.sql(
			"""
			select name from `tabAttendance`
			where employee = %(employee)s
				and attendance_date between %(from_date)s and %(to_date)s
				and docstatus < 2
				and status in ('On Leave', 'Half Day')
			""",
			{
				"employee": self.employee,
				"from_date": self.from_date,
				"to_date": self.to_date,
			},
			as_dict=True,
		)

		for row in attendance_rows:
			doc = frappe.get_doc("Attendance", row.name)
			doc.flags.ignore_permissions = True
			doc.cancel()


install_half_day_holiday_day_count()
