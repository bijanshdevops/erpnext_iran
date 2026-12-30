"""Frappe HR's employee app (/hrms) in Persian: Jalali dates and Vazirmatn.

The app is a page of its own, outside the desk, and takes no other app's files. after_request adds
ours to its HTML (public/js/employee_app.bundle.js, public/scss/employee_app.bundle.scss).
"""

import json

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
	classes = []
	if settings.persian_digits_everywhere:
		classes.append("ir-fa-digits")
	if settings.employee_app_look:
		classes.append("ir-look")
	if classes:
		# before the stylesheet's first use, so the page does not change its look while loading
		tags.insert(0, f"<script>document.documentElement.classList.add(...{json.dumps(classes)})</script>")
	response.set_data(html.replace("</head>", "\n".join(tags) + "\n</head>", 1))
