"""Frappe HR's two apps outside the desk in Persian: the employee app (/hrms) and the shift roster
(/hr). Jalali dates and Vazirmatn; the roster also right to left, and its words.

Each is a page of its own and takes no other app's files. after_request adds ours to its HTML
(public/js/employee_app.bundle.js and roster.bundle.js, and the stylesheets of the same names).
"""

import json

import frappe
from frappe import _
from frappe.utils.jinja_globals import bundled_asset

from erpnext_iran.utils.partner import partner_html
from erpnext_iran.utils.settings import get_settings

BUNDLES = {"/hrms": "employee_app", "/hr": "roster"}  # path: name of its files

# What the roster writes in English in its code, with no translation. {0} is a date, {1} the name of
# a document. js/roster.js looks for exactly these.
ROSTER_TEXTS = (
	"Roster", "Roster:", "Month View", "View", "Create", "Shift Assignment", "Shift Type", "Shift Location",
	"Shift Schedule", "Shift Schedule Assignment", "Company", "Department", "Branch", "Designation",
	"Please select a company.", "Frappe HR", "My Account", "Log Out", "Switch to Desk",
	"Search Employee", "Search", "No results found", "Clear All", "Select All", "Select option",
	"Employee", "Employee Name", "Start Date", "End Date", "Status", "Active", "Inactive",
	"Schedule Settings", "Repeat On Days", "Frequency",
	"Every Week", "Every 2 Weeks", "Every 3 Weeks", "Every 4 Weeks",
	"New Shift Assignment", "Submit", "Update", "Delete", "Confirm", "All Consecutive Shifts",
	"Delete Shift?", "Delete Shift Assignment?", "Delete Shift Schedule Assignment?",
	"[{0}] Shift Assignment {1}", "Shift for {0}",
	"This will remove Shift Assignment:", "scheduled for", "This will delete Shift Assignment:",
	"(scheduled from", "This will delete Shift Schedule Assignment:",
	"and all the shifts associated with it.",
	"Success", "Error", "Failed to perform action. Please try again later.",
	"Shift swapped successfully!", "Shift moved successfully!", "Shift deleted successfully!",
	"Shift Assignment created successfully!", "Shift Assignment updated successfully!",
	"Shift Assignment deleted successfully!", "Shift Schedule Assignment created successfully!",
	"Shift Schedule Assignment deleted successfully!",
)  # fmt: skip


def bundle_of(request, response):
	"""The files for this page, if it is one of the two."""
	path = getattr(request, "path", "") or ""
	if request.method != "GET" or response.status_code != 200 or response.mimetype != "text/html":
		return None
	return next((name for root, name in BUNDLES.items() if path == root or path.startswith(f"{root}/")), None)


def _for_script(value):
	return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def add_assets(response=None, request=None):
	bundle = bundle_of(request, response) if request and response else None
	if not bundle:
		return
	settings = get_settings()
	if settings.jalali_display == "Off":
		return
	html = response.get_data(as_text=True)
	if "</head>" not in html:
		return
	classes = []
	if settings.persian_digits_everywhere:
		classes.append("ir-fa-digits")
	if settings.employee_app_look:
		classes.append("ir-look")
	# before the stylesheet's first use, so the page does not change its look while loading
	script = f"document.documentElement.classList.add(...{json.dumps(classes)});" if classes else ""
	if bundle == "employee_app" and settings.employee_app_look:
		script += f"window.ir_partner = {_for_script(partner_html())};"
	if bundle == "roster" and frappe.local.lang == "fa":
		html = html.replace('<html lang="en">', '<html lang="fa" dir="rtl">', 1)
		script += f"window.ir_texts = {_for_script({text: _(text) for text in ROSTER_TEXTS})};"
	tags = [
		f"<script>{script}</script>" if script else "",
		f'<link rel="stylesheet" href="{bundled_asset(f"{bundle}.bundle.css", rtl=False)}">',
		f'<script src="{bundled_asset(f"{bundle}.bundle.js")}"></script>',
	]
	response.set_data(html.replace("</head>", "\n".join(filter(None, tags)) + "\n</head>", 1))
