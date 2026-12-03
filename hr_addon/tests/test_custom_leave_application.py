# Copyright (c) 2026, phamos.eu and Contributors
# See license.txt

from datetime import date
from unittest.mock import patch

import frappe
import hrms.hr.doctype.leave_application.leave_application as hrms_leave_application
from hrms.hr.doctype.leave_application.leave_application import LeaveApplication

from frappe.tests.utils import FrappeTestCase

from hrms.hr.doctype.leave_application.leave_application import InsufficientLeaveBalanceError

from hr_addon.overrides.custom_leave_application import (
	HrAddonLeaveApplication,
	_with_half_day_holidays,
	get_first_half_day_holiday,
	install_half_day_holiday_day_count,
	reduce_leave_days_for_half_day_holidays,
)


class TestHalfDayHolidayLeaveDays(FrappeTestCase):
	# 24.12 and 31.12 are both half-day holidays: 5 working days become 4.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_two_half_day_holidays_reduce_five_days_to_four(self, _mock_dates):
		self.assertEqual(
			reduce_leave_days_for_half_day_holidays(
				5, "HR-EMP-00001", "Casual Leave", "2026-12-24", "2026-12-31"
			),
			4,
		)

	# A date the user already marked as half day is not reduced a second time.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_skips_date_already_marked_half_day(self, _mock_dates):
		self.assertEqual(
			reduce_leave_days_for_half_day_holidays(
				4.5,
				"HR-EMP-00001",
				"Casual Leave",
				"2026-12-24",
				"2026-12-31",
				half_day=1,
				half_day_date="2026-12-24",
			),
			4,
		)

	# Half Day Date is the earliest half-day holiday. Later ones stay in the day count only.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_first_half_day_holiday_is_the_earliest_date(self, _mock_dates):
		self.assertEqual(
			get_first_half_day_holiday("2026-12-24", "2026-12-31"),
			date(2026, 12, 24),
		)

	def _leave_application(self):
		doc = HrAddonLeaveApplication.__new__(HrAddonLeaveApplication)
		doc.employee = "HR-EMP-00001"
		doc.leave_type = "Annual Leave"
		doc.from_date = "2026-12-24"
		doc.to_date = "2026-12-31"
		doc.half_day = 1
		doc.half_day_date = "2026-12-24"
		doc.status = "Open"
		doc.leave_balance = 4
		return doc

	# HRMS days are 4.5. After the second half-day holiday the request is 4, which matches the balance.
	@patch("hr_addon.overrides.custom_leave_application.frappe.db.get_single_value", return_value=2)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.is_lwp",
		return_value=False,
	)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.get_leave_balance_on",
		return_value={"leave_balance_for_consumption": 4},
	)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.get_number_of_leave_days",
		return_value=4.5,
	)
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_exact_balance_allows_reduced_half_day_holiday_total(self, *args):
		doc = self._leave_application()
		doc.validate_balance_leaves()
		self.assertEqual(doc.total_leave_days, 4)

	# A request still above the balance after half-day holidays stays blocked.
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.frappe.db.get_value",
		return_value=0,
	)
	@patch("hr_addon.overrides.custom_leave_application.frappe.db.get_single_value", return_value=2)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.is_lwp",
		return_value=False,
	)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.get_leave_balance_on",
		return_value={"leave_balance_for_consumption": 3},
	)
	@patch(
		"hrms.hr.doctype.leave_application.leave_application.get_number_of_leave_days",
		return_value=4.5,
	)
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_balance_below_reduced_total_stays_blocked(self, *args):
		doc = self._leave_application()
		with self.assertRaises(InsufficientLeaveBalanceError):
			doc.validate_balance_leaves()

	# Used Leaves recounts with no half-day flag when the stored total is a whole number.
	# 24.12 and 31.12 must still each count as 0.5, so 5 working days stay 4.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_balance_recount_keeps_both_half_days_when_total_is_whole(self, _mock_dates):
		count = _with_half_day_holidays(lambda *args, **kwargs: 5)
		self.assertEqual(
			count("HR-EMP-00001", "Erholungsurlaub", "2026-12-24", "2026-12-31", 0, None),
			4,
		)

	# The same recount with only the first half day already applied still drops 31.12.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[date(2026, 12, 24), date(2026, 12, 31)],
	)
	def test_balance_recount_drops_the_second_half_day_holiday(self, _mock_dates):
		count = _with_half_day_holidays(lambda *args, **kwargs: 4.5)
		self.assertEqual(
			count("HR-EMP-00001", "Erholungsurlaub", "2026-12-24", "2026-12-31", 1, "2026-12-24"),
			4,
		)

	# No half-day holiday leaves the HRMS day count unchanged.
	@patch(
		"hr_addon.overrides.custom_leave_application.get_half_day_holiday_dates",
		return_value=[],
	)
	def test_no_half_day_holiday_keeps_original_days(self, _mock_dates):
		self.assertEqual(
			reduce_leave_days_for_half_day_holidays(
				5, "HR-EMP-00001", "Casual Leave", "2026-12-24", "2026-12-31"
			),
			5,
		)


class TestHalfDayHolidayDayCountInstall(FrappeTestCase):
	def setUp(self):
		install_half_day_holiday_day_count()
		self.wrapped = hrms_leave_application.get_number_of_leave_days
		self.original = self.wrapped.__closure__[0].cell_contents

	def tearDown(self):
		hrms_leave_application.get_number_of_leave_days = self.wrapped

	# A worker that never loaded the override still has the plain HRMS count.
	# The ledger must be written with the wrapped count, or 24.12-31.12 becomes -4.5.
	def test_ledger_entry_is_written_with_the_wrapped_count(self):
		hrms_leave_application.get_number_of_leave_days = self.original
		seen = []

		def record(doc, submit=True):
			seen.append(
				getattr(hrms_leave_application.get_number_of_leave_days, "_counts_half_day_holidays", False)
			)

		doc = frappe.new_doc("Leave Application")
		with patch.object(LeaveApplication, "create_leave_ledger_entry", record):
			doc.create_leave_ledger_entry(submit=True)
		self.assertEqual(seen, [True])

	# The request and job hooks call this repeatedly. It must wrap only once.
	def test_install_wraps_only_once(self):
		install_half_day_holiday_day_count()
		install_half_day_holiday_day_count()
		self.assertIs(hrms_leave_application.get_number_of_leave_days, self.wrapped)

	def test_hooks_install_before_requests_and_jobs(self):
		method = "hr_addon.overrides.custom_leave_application.install_half_day_holiday_day_count"
		self.assertIn(method, frappe.get_hooks("before_request", app_name="hr_addon"))
		self.assertIn(method, frappe.get_hooks("before_job", app_name="hr_addon"))
