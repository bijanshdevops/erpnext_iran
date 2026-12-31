"""The sign-in page (/login, / for a visitor, /update-password) in Persian and with our look.

Frappe shows it in the browser's language: Persian offices with an English Windows got it in English.
use_site_language (before_request) gives a visitor the site's own language when that is Persian, unless
they chose another. add_look (after_request) adds public/scss/login_page.bundle.scss and the green
side with today's date to the page. Both follow the setting "New Look for the Sign-in Page".
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import escape_html, formatdate, getdate, nowdate
from frappe.utils.jinja_globals import bundled_asset

from erpnext_iran.utils.jalali import MONTH_NAMES, WEEKDAY_NAMES, to_jalali
from erpnext_iran.utils.partner import partner_html
from erpnext_iran.utils.settings import get_settings

PAGES = ("/login", "/update-password", "/hrms")
SIGN_IN_FORM = re.compile(r'<form[^>]+(?:form-login|id="reset-password")')


def use_site_language():
	request = getattr(frappe.local, "request", None)
	if not request or request.method != "GET" or frappe.session.user != "Guest" or frappe.local.lang == "fa":
		return
	path = "/" + request.path.strip("/")
	if not (path == "/" or any(path == page or path.startswith(page + "/") for page in PAGES)):
		return
	if frappe.form_dict.get("_lang") or request.cookies.get("preferred_language"):
		return
	if frappe.get_system_settings("language") != "fa" or not get_settings().login_page_look:
		return
	if path == "/":
		from frappe.website.utils import get_home_page

		if get_home_page() != "login":
			return
	frappe.local.lang = "fa"


def today_html():
	today = getdate(nowdate())
	jy, jm, jd = to_jalali(today)
	return (
		f'<div class="ir-today"><span class="ir-day">{jd}</span>'
		f'<span class="ir-day-name">{WEEKDAY_NAMES[today.weekday()]}<br>{MONTH_NAMES[jm - 1]} {jy}</span></div>'
		f'<p class="ir-gregorian">{escape_html(formatdate(today, "d MMMM yyyy"))}</p>'
	)


def add_look(response=None, request=None):
	if not request or not response or request.method != "GET" or response.mimetype != "text/html":
		return
	if frappe.session.user != "Guest" and request.path.strip("/") != "update-password":
		return
	html = response.get_data(as_text=True)
	if not SIGN_IN_FORM.search(html) or "</head>" not in html:
		return
	settings = get_settings()
	if not settings.login_page_look:
		return

	classes = ["ir-login"]
	if settings.persian_digits_everywhere and frappe.local.lang == "fa":
		classes.append("ir-fa-digits")
	head = (
		f"<script>document.documentElement.classList.add(...{json.dumps(classes)})</script>\n"
		f'<link rel="stylesheet" href="{bundled_asset("login_page.bundle.css", rtl=False)}">\n'
	)
	app_name = frappe.get_website_settings("app_name") or frappe.get_system_settings("app_name") or "ERPNext"
	date = today_html() if settings.jalali_display != "Off" else ""
	side = f'\n<aside class="ir-side"><p class="ir-app-name">{escape_html(app_name)}</p>{date}</aside>'

	html = html.replace("</head>", head + "</head>", 1)
	html = re.sub(r"<body[^>]*>", lambda match: match.group(0) + side, html, count=1)
	page, end, rest = html.rpartition("</body>")
	if end:
		html = page + partner_html() + end + rest
	# "Continue" on the button that signs in
	html = re.sub(
		r'(type="submit">\s*)' + re.escape(_("Continue")) + r"(\s*</button>)",
		lambda match: match.group(1) + _("Login") + match.group(2),
		html,
	)
	response.set_data(html)
