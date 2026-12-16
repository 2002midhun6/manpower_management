app_name = "manpower_management"
app_title = "Manpower Management"
app_publisher = "loom"
app_description = "Manpower Allocation and Workforce Management System"
app_email = "2002midhun6@gmail.com"
app_license = "mit"


doctype_js = {"Leave Application": "public/js/leave_application.js"}


get_website_user_home_page = "manpower_management.portal.get_home_page_for_user"


after_migrate = ["manpower_management.leave.setup_customizations"]


doc_events = {
	"Leave Application": {
		"validate": "manpower_management.leave.validate_leave_application",
	}
}
