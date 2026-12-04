# Copyright (c) 2026, phamos.eu and Contributors
# See license.txt

from datetime import date
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hr_addon.overrides import leave_application_api as api

HRMS = "hrms.hr.doctype.leave_application.leave_application"
BAD_EMPLOYEES = ["\n", "  ", "\t", "", None, "NO-SUCH-EMPLOYEE-2867"]


def _exists(doctype, name):
	return doctype == "Employee" and name == "HR-EMP-2867"


@patch("hr_addon.overrides.leave_application_api.frappe.db.exists", side_effect=_exists)
class TestLeaveApplicationApi(FrappeTestCase):
	def test_existing_employee_strips_and_rejects_unknown(self, _exists_mock):
		self.assertEqual(api.existing_employee("HR-EMP-2867"), "HR-EMP-2867")
		self.assertEqual(api.existing_employee("  HR-EMP-2867\n"), "HR-EMP-2867")
		for bad in BAD_EMPLOYEES + [123]:
			self.assertIsNone(api.existing_employee(bad), repr(bad))

	# The form sent "\n" and HRMS failed with "cannot unpack non-iterable NoneType object".
	def test_leave_details_for_bad_employee_is_empty_not_an_error(self, _exists_mock):
		with patch(f"{HRMS}.get_leave_details") as hrms_call:
			for bad in BAD_EMPLOYEES:
				result = api.get_leave_details(bad, "2026-12-04")
				self.assertEqual(result["leave_allocation"], {})
				self.assertIsNone(result["leave_approver"])
				self.assertIsInstance(result["lwps"], list)
			hrms_call.assert_not_called()

	def test_leave_details_for_real_employee_is_the_hrms_result(self, _exists_mock):
		with patch(f"{HRMS}.get_leave_details", return_value={"leave_allocation": {"X": 1}}) as hrms_call:
			result = api.get_leave_details("HR-EMP-2867", "2026-12-04", leave_application="HR-LAP-1")
		self.assertEqual(result, {"leave_allocation": {"X": 1}})
		hrms_call.assert_called_once_with(
			"HR-EMP-2867", "2026-12-04", for_salary_slip=False, leave_application="HR-LAP-1"
		)

	def test_leave_approver(self, _exists_mock):
		with patch(f"{HRMS}.get_leave_approver", return_value="approver@example.com") as hrms_call:
			for bad in BAD_EMPLOYEES:
				self.assertIsNone(api.get_leave_approver(bad))
			hrms_call.assert_not_called()
			self.assertEqual(api.get_leave_approver("HR-EMP-2867"), "approver@example.com")
			hrms_call.assert_called_once_with("HR-EMP-2867")

	def test_leave_approver_and_mandatory(self, _exists_mock):
		with patch(f"{HRMS}.get_leave_approver_and_mandatory", return_value={"ok": 1}) as hrms_call:
			result = api.get_leave_approver_and_mandatory("\n")
			self.assertIsNone(result["leave_approver"])
			self.assertIn(result["is_mandatory"], (0, 1))
			hrms_call.assert_not_called()
			self.assertEqual(api.get_leave_approver_and_mandatory("HR-EMP-2867"), {"ok": 1})

	def test_leave_balance(self, _exists_mock):
		with patch(f"{HRMS}.get_leave_balance_on", return_value=7) as hrms_call:
			self.assertEqual(api.get_leave_balance_on("\n", "Erholungsurlaub", "2026-12-04"), 0)
			self.assertEqual(
				api.get_leave_balance_on("  ", "Erholungsurlaub", "2026-12-04", for_consumption=1),
				{"leave_balance": 0, "leave_balance_for_consumption": 0},
			)
			hrms_call.assert_not_called()
			self.assertEqual(
				api.get_leave_balance_on(
					"HR-EMP-2867", "Erholungsurlaub", "2026-12-04", to_date="2026-12-31",
					consider_all_leaves_in_the_allocation_period=1,
				),
				7,
			)
			hrms_call.assert_called_once_with(
				"HR-EMP-2867", "Erholungsurlaub", "2026-12-04", to_date="2026-12-31",
				consider_all_leaves_in_the_allocation_period=1, for_consumption=False,
				leave_application=None,
			)

	# The half-day wrapper replaced a whitelisted HRMS function with one that is not
	# whitelisted, so the form's own day count got "not permitted" for every Employee.
	def test_number_of_leave_days(self, _exists_mock):
		with patch(f"{HRMS}.get_number_of_leave_days", return_value=4) as hrms_call, patch(
			"hr_addon.overrides.custom_leave_application.install_half_day_holiday_day_count"
		) as install:
			for bad in BAD_EMPLOYEES:
				self.assertIsNone(api.get_number_of_leave_days(bad, "X", "2026-12-24", "2026-12-31"))
			hrms_call.assert_not_called()
			self.assertEqual(
				api.get_number_of_leave_days("HR-EMP-2867", "X", "2026-12-24", "2026-12-31", 1, "2026-12-24"), 4
			)
			hrms_call.assert_called_once_with("HR-EMP-2867", "X", "2026-12-24", "2026-12-31", 1, "2026-12-24", None)
			install.assert_called_once()

	def test_hooks_route_the_form_calls_here(self, _exists_mock):
		overrides = frappe.get_hooks("override_whitelisted_methods", app_name="hr_addon")
		for method in ("get_leave_details", "get_leave_approver", "get_leave_approver_and_mandatory", "get_leave_balance_on", "get_number_of_leave_days"):
			self.assertEqual(
				overrides[f"{HRMS}.{method}"], [f"hr_addon.overrides.leave_application_api.{method}"]
			)


CLA = "hr_addon.overrides.custom_leave_application"


@patch("hr_addon.overrides.leave_application_api.frappe.db.exists", side_effect=_exists)
class TestHalfDayFormCallsWithBadEmployee(FrappeTestCase):
	# A line break in Employee is counted as "no Employee yet", not a TypeError.
	def test_half_day_dates_ignore_a_bad_employee(self, _exists_mock):
		with patch(f"{CLA}.get_half_day_holiday_dates", return_value=["d"]) as original:
			for bad in ["\n", "  ", "NO-SUCH-EMPLOYEE-2867"]:
				self.assertEqual(api.get_half_day_holiday_dates("2026-12-24", "2026-12-31", bad, "X"), ["d"])
				original.assert_called_with("2026-12-24", "2026-12-31", None, "X")
			api.get_half_day_holiday_dates("2026-12-24", "2026-12-31", "HR-EMP-2867", "X")
			original.assert_called_with("2026-12-24", "2026-12-31", "HR-EMP-2867", "X")
			api.get_half_day_holiday_dates("2026-12-24", "2026-12-31", None, "X")
			original.assert_called_with("2026-12-24", "2026-12-31", None, "X")

	def test_first_half_day_ignores_a_bad_employee(self, _exists_mock):
		with patch(f"{CLA}.get_first_half_day_holiday", return_value="2026-12-24") as original:
			self.assertEqual(api.get_first_half_day_holiday("2026-12-24", "2026-12-31", "\n", "X"), "2026-12-24")
			original.assert_called_with("2026-12-24", "2026-12-31", None, "X")
			self.assertEqual(api.get_first_half_day_holiday("2026-12-24", "2026-12-31", "HR-EMP-2867", "X"), "2026-12-24")
			original.assert_called_with("2026-12-24", "2026-12-31", "HR-EMP-2867", "X")

	def test_total_leave_days(self, _exists_mock):
		with patch(f"{CLA}.get_total_leave_days", return_value=4) as original:
			for bad in ["\n", "  ", "NO-SUCH-EMPLOYEE-2867"]:
				self.assertIsNone(api.get_total_leave_days(bad, "X", "2026-12-24", "2026-12-31"))
			original.assert_not_called()
			# A real Employee and an empty one keep the old behaviour.
			self.assertEqual(api.get_total_leave_days("HR-EMP-2867", "X", "2026-12-24", "2026-12-31", 1, "2026-12-24"), 4)
			original.assert_called_with("HR-EMP-2867", "X", "2026-12-24", "2026-12-31", 1, "2026-12-24")
			api.get_total_leave_days("", "X", "2026-12-24", "2026-12-31")
			original.assert_called_with("", "X", "2026-12-24", "2026-12-31", None, None)

	# Saving with an unknown Employee (form check bypassed) reached the holiday list lookup
	# with no Employee and failed with a TypeError before HRMS could validate.
	def test_save_with_unknown_employee_skips_the_half_day_step(self, _exists_mock):
		from hr_addon.overrides.custom_leave_application import HrAddonLeaveApplication

		doc = HrAddonLeaveApplication.__new__(HrAddonLeaveApplication)
		doc.from_date, doc.to_date, doc.leave_type = "2026-12-24", "2026-12-31", "X"
		doc.half_day, doc.half_day_date = 0, None
		with patch(f"{CLA}.frappe.db.exists", side_effect=_exists), patch(
			f"{CLA}.get_first_half_day_holiday", return_value=date(2026, 12, 24)
		) as first:
			for bad in [None, "", "NO-SUCH-EMPLOYEE-2867"]:
				doc.employee = bad
				doc.set_first_half_day_holiday()
				self.assertEqual((doc.half_day, doc.half_day_date), (0, None))
			first.assert_not_called()
			doc.employee = "HR-EMP-2867"
			doc.set_first_half_day_holiday()
			self.assertEqual((doc.half_day, doc.half_day_date), (1, date(2026, 12, 24)))

	# hr_addon's form script calls these directly; only HRMS methods are overridden.
	def test_hr_addon_form_calls_are_not_overridden(self, _exists_mock):
		overrides = frappe.get_hooks("override_whitelisted_methods", app_name="hr_addon")
		self.assertFalse([m for m in overrides if m.startswith("hr_addon.")])

	# Only the guarded functions are open to the browser; the originals are Python only.
	def test_only_guarded_functions_are_whitelisted(self, _exists_mock):
		from hr_addon.overrides import custom_leave_application as cla

		for method in ("get_half_day_holiday_dates", "get_first_half_day_holiday", "get_total_leave_days"):
			self.assertNotIn(getattr(cla, method), frappe.whitelisted, method)
			self.assertIn(getattr(api, method), frappe.whitelisted, method)
		self.assertFalse(hasattr(cla, "get_half_day_holiday_in_leave"))
