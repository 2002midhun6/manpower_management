app_name = "manpower_management"
app_title = "Manpower Management"
app_publisher = "loom"
app_description = "Manpower Allocation and Workforce Management System"
app_email = "2002midhun6@gmail.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "manpower_management",
# 		"logo": "/assets/manpower_management/logo.png",
# 		"title": "Manpower Management",
# 		"route": "/manpower_management",
# 		"has_permission": "manpower_management.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `manpower_management/dock/manpower_management/manpower_management.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/manpower_management/css/manpower_management.css"
# app_include_js = "/assets/manpower_management/js/manpower_management.js"

# include js, css files in header of web template
# web_include_css = "/assets/manpower_management/css/manpower_management.css"
# web_include_js = "/assets/manpower_management/js/manpower_management.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "manpower_management/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
doctype_js = {"Leave Application": "public/js/leave_application.js"}  # Milestone 4 buttons
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "manpower_management/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Milestone 5: every role lands on its own page after login (admins keep the desk)
# Allocation Manager -> /allocation-board, HR -> /hr-leaves, Customer -> /request-service, Employee -> /my-schedule
get_website_user_home_page = "manpower_management.portal.get_home_page_for_user"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "manpower_management.utils.jinja_methods",
# 	"filters": "manpower_management.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "manpower_management.install.before_install"
# after_install = "manpower_management.install.after_install"

# Milestone 4: custom fields on Leave Application + Allocation Manager read access
after_migrate = ["manpower_management.leave.setup_customizations"]

# Uninstallation
# ------------

# before_uninstall = "manpower_management.uninstall.before_uninstall"
# after_uninstall = "manpower_management.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "manpower_management.utils.before_app_install"
# after_app_install = "manpower_management.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "manpower_management.utils.before_app_uninstall"
# after_app_uninstall = "manpower_management.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "manpower_management.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "manpower_management.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "manpower_management.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["manpower_management.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Milestone 4: detect work clashes and block approval until replaced
doc_events = {
	"Leave Application": {
		"validate": "manpower_management.leave.validate_leave_application",
	}
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"manpower_management.tasks.all"
# 	],
# 	"daily": [
# 		"manpower_management.tasks.daily"
# 	],
# 	"hourly": [
# 		"manpower_management.tasks.hourly"
# 	],
# 	"weekly": [
# 		"manpower_management.tasks.weekly"
# 	],
# 	"monthly": [
# 		"manpower_management.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "manpower_management.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "manpower_management.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "manpower_management.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "manpower_management.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["manpower_management.utils.before_request"]
# after_request = ["manpower_management.utils.after_request"]

# Job Events
# ----------
# before_job = ["manpower_management.utils.before_job"]
# after_job = ["manpower_management.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"manpower_management.auth.validate"
# ]

# on_social_login = "manpower_management.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

