"""Frappe HR's employee app (/hrms) in Persian: Jalali dates and Vazirmatn.

The app is a page of its own, outside the desk, and takes no other app's files. after_request adds
ours to its HTML (public/js/employee_app.js, public/scss/employee_app.bundle.scss).
"""

import frappe
from frappe.utils.jinja_globals import bundled_asset

from erpnext_iran.utils.settings import get_settings


def is_app_page(request, response):
	path = getattr(request, "path", "") or ""
	return (
		(path == "/hrms" or path.startswith("/hrms/"))
		and request.method == "GET"
		and response.status_code == 200
		and response.mimetype == "text/html"
	)


def add_assets(response=None, request=None):
	if not request or not response or not is_app_page(request, response):
		return
	settings = get_settings()
	if settings.jalali_display == "Off":
		return
	html = response.get_data(as_text=True)
	if "</head>" not in html:
		return
	tags = [
		f'<link rel="stylesheet" href="{bundled_asset("employee_app.bundle.css", rtl=False)}">',
		f'<script src="{bundled_asset("employee_app.bundle.js")}"></script>',
	]
	if settings.persian_digits_everywhere:
		tags.append('<script>document.documentElement.classList.add("ir-fa-digits")</script>')
	response.set_data(html.replace("</head>", "\n".join(tags) + "\n</head>", 1))
