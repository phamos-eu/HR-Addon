from . import __version__ as app_version

app_name = "hr_addon"
app_title = "HR Addon"
app_publisher = "phamos.eu"
app_description = "Addon for Erpnext attendance and employee checkins"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "support@phamos.eu"
app_license = "MIT"

after_install = "hr_addon.install.after_install"
after_migrate = "hr_addon.hr_addon.doctype.workday.workday.create_background_job_for_workday_generation_after_install"

fixtures = [
	{"dt": "Custom Field", "filters": [
		["module", "=", "HR Addon"]
	]},
    {
        "dt": "DocType Link",
        "filters": [
            ["parenttype", "=", "DocType"],
            ["parent", "in", ["Employee","Attendance"]],
        ]
    },
]
doctype_js = {
	"HR Settings" : "public/js/hr_settings.js",
	"Employee": "public/js/employee.js",
	"Leave Application": "public/js/leave_application.js",
	"Attendance": "public/js/attendance.js",
}

required_apps = ["hrms"]

doc_events = {
	"Leave Application": {
		"validate": "hr_addon.events.leave_application.validate_leave_application",
		"on_change": "hr_addon.hr_addon.doctype.hr_addon_settings.hr_addon_settings.export_calendar",
		"on_cancel": [
			"hr_addon.hr_addon.doctype.hr_addon_settings.hr_addon_settings.export_calendar",
			"hr_addon.events.leave_application.restore_overtime_on_leave_cancel",
			"hr_addon.hr_addon.kurzarbeit.restore_workdays_on_kurzarbeit_cancel",
		],
		"on_submit": [
			"hr_addon.events.leave_application.reduce_overtime_on_leave_submit",
			"hr_addon.hr_addon.kurzarbeit.apply_kurzarbeit_on_leave_submit",
		],
	},
	"Attendance": {
		"on_submit": "hr_addon.events.attendance.create_overtime_ledger_entry_on_attendance_submit",
		"on_cancel": [
			"hr_addon.events.attendance.cancel_overtime_ledger_entry_on_attendance_cancel",
			"hr_addon.events.attendance.clear_workday_reference_on_attendance_trash",
		],
		"on_trash": "hr_addon.events.attendance.clear_workday_reference_on_attendance_trash",
	},
	"Overtime Ledger Entry": {
		"after_insert": "hr_addon.events.overtime_ledger.after_insert_overtime_ledger_entry",
	},
}

scheduler_events = {
	"yearly": [
		"hr_addon.hr_addon.doctype.weekly_working_hours.weekly_working_hours.set_from_to_dates",
	],
	"daily": [
		"hr_addon.hr_addon.doctype.hr_addon_settings.hr_addon_settings.send_work_anniversary_notification",
		"hr_addon.hr_addon.doctype.hr_addon_settings.hr_addon_settings.repost_all_overtime_ledger_entries",
	]
}

override_doctype_class = {
	"Leave Application": "hr_addon.overrides.custom_leave_application.HrAddonLeaveApplication",
}

# Count every Half Day Holiday in the HRMS day count in every web worker and
# background job, not only in a process that happened to load the override.
before_request = ["hr_addon.overrides.custom_leave_application.install_half_day_holiday_day_count"]
before_job = ["hr_addon.overrides.custom_leave_application.install_half_day_holiday_day_count"]

# HRMS Leave Application form calls: an empty or unknown Employee (e.g. a pasted line break)
# returns no data instead of a TypeError. A real Employee goes to HRMS unchanged.
override_whitelisted_methods = {
	"hrms.hr.doctype.leave_application.leave_application.get_leave_details": "hr_addon.overrides.leave_application_api.get_leave_details",
	"hrms.hr.doctype.leave_application.leave_application.get_leave_approver": "hr_addon.overrides.leave_application_api.get_leave_approver",
	"hrms.hr.doctype.leave_application.leave_application.get_leave_approver_and_mandatory": "hr_addon.overrides.leave_application_api.get_leave_approver_and_mandatory",
	"hrms.hr.doctype.leave_application.leave_application.get_leave_balance_on": "hr_addon.overrides.leave_application_api.get_leave_balance_on",
	"hrms.hr.doctype.leave_application.leave_application.get_number_of_leave_days": "hr_addon.overrides.leave_application_api.get_number_of_leave_days",
}