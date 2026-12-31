"""The public demo site (demo/ in the repository): a sample company with Iranian settings and some
documents of each kind, and a guest user with limited roles.

The guards below only act on a site whose config names its demo user (erpnext_iran_demo_user),
so they keep visitors from locking each other out there and do nothing anywhere else.
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from erpnext_iran.utils.jalali import jalali_year_range, to_jalali
from erpnext_iran.utils.persian import to_persian_digits
from erpnext_iran.utils.validators import is_valid_legal_national_id, is_valid_national_code

APP_TITLE = "GreenLanCo ERP"
COMPANY = "شرکت نمونه فانوس"
ABBR = "FNS"
ROLES = [
	"Accounts User", "Accounts Manager", "Sales User", "Sales Manager", "Purchase User",
	"Purchase Manager", "Stock User", "Stock Manager", "HR User", "HR Manager", "Report Manager",
	"Projects User", "Projects Manager",
]  # fmt: skip


def demo_user():
	return frappe.conf.get("erpnext_iran_demo_user")


# what could keep the next visitor from signing in
LOGIN_FIELDS = ("enabled", "email", "username", "mobile_no", "restrict_ip", "login_before", "login_after",
				"simultaneous_sessions", "bypass_restrict_ip_check_if_2fa_enabled")  # fmt: skip


def protect_demo_user(doc, method=None):
	"""User.before_validate: the demo user's password and login settings stay as the demo set them.
	Not validate: by then User has moved the new password out of the document."""
	if not demo_user() or doc.name != demo_user() or frappe.session.user == "Administrator":
		return
	changed = any(doc.has_value_changed(field) for field in LOGIN_FIELDS if doc.meta.has_field(field))
	if doc.get("new_password") or changed or doc.is_new():
		frappe.throw(_("The demo user cannot be changed in the demo"))


@frappe.whitelist(allow_guest=True)
def update_password(new_password, logout_all_sessions=0, key=None, old_password=None):
	"""Frappe's update_password, refused for the demo user (it does not go through User.validate)."""
	from frappe.core.doctype.user.user import update_password as frappe_update_password

	if demo_user() and frappe.session.user == demo_user():
		frappe.throw(_("The demo user cannot be changed in the demo"))
	return frappe_update_password(new_password, logout_all_sessions, key, old_password)


def _valid(prefix, is_valid, length):
	"""prefix completed to a valid code with the one check digit that makes it valid."""
	return next(code for code in (prefix + str(d) for d in range(10)) if len(code) == length and is_valid(code))


def setup(user, password, reset_hours=6):
	"""Complete the setup wizard and fill a fresh site with the demo company and documents."""
	frappe.set_user("Administrator")
	jalali_year = to_jalali(getdate(nowdate()))[0]
	_setup_wizard(jalali_year)

	from erpnext_iran.overrides import amount_in_words, budget_periods
	from erpnext_iran.setup.api import setup_company

	setup_company(COMPANY, apply_chart=1, create_taxes=1, vat_rate=10, jalali_year=jalali_year,
				  create_holiday_list=1, rename_warehouses=1, system_defaults=1)  # fmt: skip
	_site_settings(user, password, reset_hours)
	_master_data()
	amount_in_words.apply()
	budget_periods.apply()
	frappe.local.lang = "fa"  # amounts in words and tax tables are written into the documents
	_documents()
	_budget(str(jalali_year))
	_payroll()
	frappe.local.lang = "en"
	_persian_names()
	_user(user, password)
	_employee_app(user, jalali_year)
	_shifts()
	_project(user, jalali_year)
	frappe.db.commit()


def _setup_wizard(jalali_year):
	if frappe.is_setup_complete():
		return
	from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

	start, end = jalali_year_range(jalali_year)
	# not admin@example.com: that is Administrator's own address, and Frappe 16 wants it unique
	setup_complete({
		"language": "English", "country": "Iran", "timezone": "Asia/Tehran", "currency": "IRR",
		"full_name": "مدیر سیستم", "email": "manager@example.com", "company_name": COMPANY,
		"company_abbr": ABBR, "chart_of_accounts": "Standard", "fy_start_date": str(start), "fy_end_date": str(end),
	})  # fmt: skip
	frappe.db.commit()


def _site_settings(user, password, reset_hours):
	frappe.db.set_single_value("System Settings", "language", "fa")
	frappe.db.set_single_value("System Settings", "app_name", APP_TITLE)
	frappe.db.set_single_value("System Settings", "login_with_email_link", 0)  # emails are muted
	frappe.db.set_single_value("Website Settings", "app_name", APP_TITLE)  # "Login to ..." on the login page
	frappe.db.set_single_value("Website Settings", "disable_signup", 1)
	set_login_notice(user, password, reset_hours)
	settings = frappe.get_doc("Iran Localization Settings")
	settings.moadian_enabled = 0
	settings.glass_theme = frappe.__version__.startswith("15.")  # version 16 has its own look
	settings.save()
	if frappe.get_meta("System Settings").has_field("enable_mcp"):  # Frappe 16, where it is on by default
		frappe.db.set_single_value("System Settings", "enable_mcp", 0)  # the demo's login is public
	frappe.get_doc({
		"doctype": "Note", "title": "به دموی " + APP_TITLE + " خوش آمدید", "public": 1, "notify_on_login": 1,
		"notify_on_every_login": 1,
		"content": (
			"<p>این یک نمونهٔ آزمایشی از <b>" + APP_TITLE + "</b>، سازگار با ERPNext، است: تقویم شمسی، کدینگ حساب‌های ایرانی، "
			"ارزش افزوده، چک صیادی، دفاتر قانونی و حقوق و دستمزد با داده‌های فرضی «" + COMPANY + "».</p>"
			f"<p>هر تغییری بدهید، هر {reset_hours} ساعت همه‌چیز به حالت اول برمی‌گردد. ارسال ایمیل و ارسال به "
			"سامانهٔ مؤدیان در این دمو خاموش است.</p>"
			'<p>کد و راهنمای نصب: <a href="https://github.com/bijanshdevops/erpnext_iran">github.com/bijanshdevops/erpnext_iran</a></p>'
		),
	}).insert(ignore_permissions=True)  # fmt: skip


def clear_assets_cache():
	"""Forget the cached map of built CSS/JS files.

	Frappe keeps assets.json in the shared Redis cache, and `bench clear-cache` leaves it there.
	After a new image (new file hashes) pages would link to files that are gone.
	"""
	frappe.cache.delete_value("assets_json", shared=True)


def set_login_notice(user, password, reset_hours=6):
	"""The demo login under the login box (also run on its own to update a running demo)."""
	frappe.db.set_single_value("Website Settings", "head_html", LOGIN_NOTICE.format(
		user=user, password=password, hours=to_persian_digits(reset_hours)))  # fmt: skip
	frappe.db.commit()


LOGIN_NOTICE = """<style>:where(.ir-demo-note) {{ margin-top: 16px; line-height: 1.9; text-align: right; }}</style>
<script>
document.addEventListener("DOMContentLoaded", function () {{
	// the login form, wherever Frappe shows it: /login, and / for a visitor who is not signed in
	var form = document.querySelector("form.form-login");
	var card = form && form.closest(".login-content");
	if (!card) return;
	// under the login box, as wide as it
	var box = document.createElement("div");
	box.setAttribute("dir", "rtl");
	box.className = "page-card ir-demo-note";
	box.innerHTML = "<b>این یک دموست.</b> همه‌چیز پر شده است؛ فقط «ورود» را بزنید."
		+ "<br>نام کاربری: <code>{user}</code><br>رمز: <code>{password}</code>"
		+ "<br>داده‌ها فرضی‌اند و هر {hours} ساعت به حالت اول برمی‌گردند.";
	card.parentNode.insertBefore(box, card.nextSibling);
	var email = document.getElementById("login_email"), pass = document.getElementById("login_password");
	if (email && !email.value) email.value = "{user}";
	if (pass && !pass.value) pass.value = "{password}";
}});
</script>"""


def _group(doctype, name, parent):
	field = frappe.scrub(doctype) + "_name"
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, field: name, "parent_" + frappe.scrub(doctype): parent}).insert()
	return name


ITEMS = [
	# code, name, group, stock item, buying rate, selling rate, Moadian goods ID
	("LAPTOP-14", "لپ‌تاپ ۱۴ اینچ", "کالاهای دیجیتال", 1, 380_000_000, 450_000_000, "2710000138624"),
	("PRINTER-LJ", "چاپگر لیزری", "کالاهای دیجیتال", 1, 95_000_000, 120_000_000, "2710000138631"),
	("MOUSE-W", "ماوس بی‌سیم", "کالاهای دیجیتال", 1, 2_400_000, 3_500_000, "2710000138648"),
	("SRV-INSTALL", "خدمات نصب و راه‌اندازی", "خدمات", 0, 0, 15_000_000, "2720000114542"),
]
CUSTOMERS = [
	# name, type, national ID prefix (completed to a valid one)
	("فروشگاه رایان", "Company", "1032065476", is_valid_legal_national_id, 11),
	("سارا احمدی", "Individual", "006824593", is_valid_national_code, 10),
	("شرکت ساختمانی البرز", "Company", "1010217304", is_valid_legal_national_id, 11),
]
SUPPLIERS = [
	("شرکت فناوران پارس", "1040056283", is_valid_legal_national_id, 11),
	("بازرگانی آریا", "1086147929", is_valid_legal_national_id, 11),
]


def _master_data():
	for group in ("کالاهای دیجیتال", "خدمات"):
		_group("Item Group", group, "All Item Groups")
	customers = _group("Customer Group", "مشتریان", "All Customer Groups")
	suppliers = _group("Supplier Group", "تأمین‌کنندگان داخلی", "All Supplier Groups")
	frappe.db.set_value("UOM", "Nos", "ir_moadian_unit_code", "1627")

	for code, name, group, stock, buying, selling, stuff_id in ITEMS:
		if frappe.db.exists("Item", code):
			continue
		frappe.get_doc({
			"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos",
			"is_stock_item": stock, "ir_stuff_id": stuff_id, "valuation_rate": buying or 0,
		}).insert()  # fmt: skip
		frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": "Standard Selling",
						"price_list_rate": selling}).insert()  # fmt: skip
		if buying:
			frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": "Standard Buying",
							"price_list_rate": buying}).insert()  # fmt: skip

	for name, kind, prefix, is_valid, length in CUSTOMERS:
		if not frappe.db.exists("Customer", {"customer_name": name}):
			frappe.get_doc({
				"doctype": "Customer", "customer_name": name, "customer_type": kind, "customer_group": customers,
				"ir_person_type": "Legal Entity" if kind == "Company" else "Natural Person",
				"ir_national_id": _valid(prefix, is_valid, length),
			}).insert()  # fmt: skip
	for name, prefix, is_valid, length in SUPPLIERS:
		if not frappe.db.exists("Supplier", {"supplier_name": name}):
			frappe.get_doc({
				"doctype": "Supplier", "supplier_name": name, "supplier_group": suppliers,
				"ir_person_type": "Legal Entity", "ir_national_id": _valid(prefix, is_valid, length),
			}).insert()  # fmt: skip


def _party(doctype, name):
	field = "customer_name" if doctype == "Customer" else "supplier_name"
	return frappe.db.get_value(doctype, {field: name})


def _taxes(doctype, invoice):
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	template_doctype = f"{'Sales' if doctype == 'Sales Invoice' else 'Purchase'} Taxes and Charges Template"
	template = frappe.db.get_value(template_doctype, {"company": COMPANY}, "name")
	if template:
		invoice.taxes_and_charges = template
		invoice.extend("taxes", get_taxes_and_charges(template_doctype, template))


def _invoice(doctype, party, days_ago, items, update_stock=1, project=None):
	party_field = "customer" if doctype == "Sales Invoice" else "supplier"
	warehouse = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0}, "name", order_by="creation")
	date = add_days(nowdate(), -days_ago)
	invoice = frappe.get_doc({
		"doctype": doctype, "company": COMPANY, party_field: party, "posting_date": date, "set_posting_time": 1,
		"due_date": add_days(date, 30), "currency": "IRR", "conversion_rate": 1, "update_stock": update_stock,
		"language": "fa", "project": project,
		"items": [
			{"item_code": code, "qty": qty, "rate": rate, "warehouse": warehouse, "project": project}
			for code, qty, rate in items
		],
	})  # fmt: skip
	_taxes(doctype, invoice)
	invoice.insert()
	invoice.submit()
	return invoice


def _documents():
	if frappe.db.exists("Purchase Invoice", {"company": COMPANY}):
		return
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	pars, arya = _party("Supplier", "شرکت فناوران پارس"), _party("Supplier", "بازرگانی آریا")
	_invoice("Purchase Invoice", pars, 40, [("LAPTOP-14", 10, 380_000_000), ("PRINTER-LJ", 6, 95_000_000)])
	_invoice("Purchase Invoice", arya, 35, [("MOUSE-W", 50, 2_400_000)])

	rayan, sara, alborz = (_party("Customer", n) for n in ("فروشگاه رایان", "سارا احمدی", "شرکت ساختمانی البرز"))
	first = _invoice("Sales Invoice", rayan, 25, [("LAPTOP-14", 3, 450_000_000), ("MOUSE-W", 10, 3_500_000)])
	_invoice("Sales Invoice", sara, 18, [("LAPTOP-14", 1, 450_000_000), ("SRV-INSTALL", 1, 15_000_000)])
	third = _invoice("Sales Invoice", alborz, 9, [("PRINTER-LJ", 2, 120_000_000), ("SRV-INSTALL", 2, 15_000_000)])

	payment = get_payment_entry("Sales Invoice", first.name)
	payment.posting_date = add_days(nowdate(), -20)
	payment.reference_no, payment.reference_date = "واریز ۱۲۳۴", payment.posting_date
	payment.insert()
	payment.submit()

	cheque = frappe.get_doc({
		"doctype": "IR Cheque", "cheque_type": "Received", "company": COMPANY, "party_type": "Customer",
		"party": alborz, "sayad_id": "1405123456789012", "serial": "۴۵۶۷۸", "amount": third.grand_total,
		"issue_date": add_days(nowdate(), -9), "due_date": add_days(nowdate(), 21),
	}).insert()  # fmt: skip
	cheque.submit()


def _budget(fiscal_year):
	"""For the Budget Variance report: the cost of goods sold, 1.5 billion rials a month."""
	from erpnext.accounts.doctype.budget.budget import Budget

	if not hasattr(Budget, "get_budget_periods") or frappe.db.exists("Budget", {"company": COMPANY}):
		return  # version 15 has another kind of budget
	expense = frappe.db.get_value(
		"GL Entry",
		{"company": COMPANY, "account": ["like", "5101 - %"], "is_cancelled": 0},
		["account", "cost_center"],
		as_dict=True,
	)
	if not expense:
		return
	budget = frappe.get_doc({
		"doctype": "Budget", "company": COMPANY, "budget_against": "Cost Center",
		"cost_center": expense.cost_center, "account": expense.account,
		"from_fiscal_year": fiscal_year, "to_fiscal_year": fiscal_year,
		"budget_amount": 18_000_000_000, "distribution_frequency": "Monthly", "distribute_equally": 1,
		"applicable_on_booking_actual_expenses": 1,
		# visitors make invoices of their own
		"action_if_annual_budget_exceeded": "Ignore",
		"action_if_accumulated_monthly_budget_exceeded": "Ignore",
	}).insert()  # fmt: skip
	budget.submit()


def _payroll():
	if "hrms" not in frappe.get_installed_apps() or frappe.db.exists("Salary Slip", {"company": COMPANY}):
		return
	from erpnext_iran.payroll.setup import setup_iran_payroll
	from erpnext_iran.utils.jalali import to_gregorian
	from erpnext_iran.utils.jalali_periods import add_jalali_months

	structure = setup_iran_payroll(COMPANY)
	frappe.db.set_value("Company", COMPANY, {"ir_ss_workshop_code": "1234567890",
											 "ir_ss_workshop_address": "تهران، خیابان آزادی"})  # fmt: skip
	jy, jm, _jd = to_jalali(getdate(nowdate()))
	py, pm = add_jalali_months(jy, jm, -1)  # last month, so the slip is complete
	start = to_gregorian(py, pm, 1)
	end = add_days(to_gregorian(jy, jm, 1), -1)
	for first, last, gender, married, base, joined in (
		("رضا", "محمدی", "Male", "Married", 12_000_000, "2021-04-10"),
		("مریم", "کریمی", "Female", "Single", 9_000_000, "2024-06-01"),
	):
		employee = frappe.get_doc({
			"doctype": "Employee", "first_name": first, "last_name": last, "gender": gender,
			"date_of_birth": "1990-05-20", "date_of_joining": joined, "company": COMPANY,
			"marital_status": married, "ir_children": 1 if married == "Married" else 0,
			"ir_national_id": _valid("00123456" + str(len(first)), is_valid_national_code, 10),
			"ir_insurance_number": "00" + str(12345670 + len(first)), "ir_father_name": "علی",
			"ir_id_number": "1234", "ir_id_issue_place": "تهران", "ir_ss_job_code": "123456",
			"designation": None, "status": "Active",
		}).insert()  # fmt: skip
		frappe.get_doc({
			"doctype": "Salary Structure Assignment", "employee": employee.name, "salary_structure": structure,
			"company": COMPANY, "from_date": start, "base": base, "currency": "IRR",
		}).insert().submit()  # fmt: skip
		slip = frappe.get_doc({
			"doctype": "Salary Slip", "employee": employee.name, "posting_date": end, "start_date": start,
			"end_date": end, "payroll_frequency": "Monthly",
		}).insert()  # fmt: skip
		slip.submit()


# Frappe HR and ERPNext make these records in English when they are installed (that is before a site
# has a language), and a record's name is data: no translation reaches it. Names are Persian here.
NAMED_RECORDS = {
	"Leave Type": {
		"Casual Leave": "مرخصی موردی", "Compensatory Off": "مرخصی جبرانی", "Sick Leave": "مرخصی استعلاجی",
		"Privilege Leave": "مرخصی استحقاقی", "Leave Without Pay": "مرخصی بدون حقوق",
	},
	"Employment Type": {
		"Full-time": "تمام‌وقت", "Part-time": "پاره‌وقت", "Probation": "آزمایشی", "Contract": "قراردادی",
		"Commission": "پورسانتی", "Piecework": "کارمزدی", "Intern": "کارآموز", "Apprentice": "شاگرد",
	},
	"Expense Claim Type": {
		"Calls": "تلفن", "Food": "غذا", "Medical": "درمان", "Others": "سایر", "Travel": "سفر",
	},
	"Job Applicant Source": {
		"Website Listing": "آگهی وب‌سایت", "Walk In": "مراجعه حضوری", "Employee Referral": "معرفی کارکنان",
		"Campaign": "کمپین",
	},
	"Offer Term": {
		"Date of Joining": "تاریخ شروع به کار", "Annual Salary": "حقوق سالانه", "Probationary Period": "دوره آزمایشی",
		"Employee Benefits": "مزایای کارکنان", "Working Hours": "ساعت کار", "Stock Options": "سهام تشویقی",
		"Department": "دپارتمان", "Job Description": "شرح شغل", "Responsibilities": "مسئولیت‌ها",
		"Leaves per Year": "مرخصی سالانه", "Notice Period": "مهلت اعلام ترک کار", "Incentives": "پاداش‌ها",
	},
	"Department": {  # not All Departments: the department tree looks that name up
		"Accounts": "حسابداری", "Marketing": "بازاریابی", "Sales": "فروش",
		"Purchase": "خرید", "Operations": "عملیات", "Production": "تولید", "Dispatch": "ارسال کالا",
		"Customer Service": "خدمات مشتریان", "Human Resources": "منابع انسانی", "Management": "مدیریت",
		"Quality Management": "مدیریت کیفیت", "Research & Development": "تحقیق و توسعه", "Legal": "حقوقی",
	},
}  # fmt: skip


def _persian_names():
	for doctype, names in NAMED_RECORDS.items():
		for english, persian in names.items():
			if doctype == "Department":
				for name, company in frappe.get_all(
					"Department", {"department_name": english}, ["name", "company"], as_list=1
				):
					frappe.db.set_value("Department", name, "department_name", persian)
					frappe.rename_doc("Department", name, f"{persian} - {ABBR}" if company else persian, force=True)
			elif frappe.db.exists(doctype, english):
				frappe.rename_doc(doctype, english, persian, force=True)


def _user(user, password):
	if not frappe.db.exists("User", user):
		frappe.get_doc({
			"doctype": "User", "email": user, "first_name": "کاربر دمو", "language": "fa",
			"send_welcome_email": 0, "user_type": "System User",
			"roles": [{"role": role} for role in ROLES if frappe.db.exists("Role", role)],
		}).insert(ignore_permissions=True)  # fmt: skip
	from frappe.utils.password import update_password

	update_password(user, password)
	frappe.defaults.set_user_default("Company", COMPANY, user)
	tune_user(user)


def _employee_app(user, jalali_year):
	"""Make the demo user one of the employees, so Frappe HR's employee app (/hrms) opens for them,
	with some leave to take and this month's attendance."""
	name = frappe.db.get_value("Employee", {"company": COMPANY, "first_name": "رضا"})
	if not name:
		return
	employee = frappe.get_doc("Employee", name)
	employee.user_id = user
	employee.create_user_permission = 0  # it would hide the other employees from this user
	employee.save()
	frappe.get_doc("User", user).add_roles("Employee")

	start, end = jalali_year_range(jalali_year)
	if not frappe.db.exists("Payroll Period", {"company": COMPANY}):  # the app lists salary slips by it
		period = frappe.get_doc({"doctype": "Payroll Period", "company": COMPANY, "start_date": start, "end_date": end})
		period.insert(set_name=f"سال {jalali_year}")
	for leave_type, days in (("مرخصی استحقاقی", 26), ("مرخصی استعلاجی", 3)):
		if frappe.db.exists("Leave Type", leave_type):
			frappe.get_doc({
				"doctype": "Leave Allocation", "employee": name, "leave_type": leave_type,
				"from_date": start, "to_date": end, "new_leaves_allocated": days,
			}).insert().submit()  # fmt: skip

	today = getdate(nowdate())
	for days_ago in range(25, 0, -1):
		date = getdate(add_days(today, -days_ago))
		if date.weekday() in (3, 4):  # Thursday and Friday
			continue
		status = {4: "Absent", 11: "Half Day"}.get(days_ago, "Present")
		frappe.get_doc({
			"doctype": "Attendance", "employee": name, "company": COMPANY, "attendance_date": date, "status": status,
		}).insert().submit()  # fmt: skip


def _shifts():
	"""For Frappe HR's shift roster (/hr): four more employees, three shifts that change every week, from
	the week the Jalali month starts in, and a leave."""
	if not frappe.db.exists("DocType", "Shift Assignment") or frappe.db.exists("Shift Type", "شیفت صبح"):
		return
	for name, start, end, color in (
		("شیفت صبح", "07:00:00", "15:00:00", "Green"),
		("شیفت عصر", "15:00:00", "23:00:00", "Orange"),
		("شیفت شب", "23:00:00", "07:00:00", "Violet"),
	):
		shift = {"doctype": "Shift Type", "start_time": start, "end_time": end, "color": color}
		frappe.get_doc(shift).insert(set_name=name)

	designations = {"رضا": "کارشناس فروش", "مریم": "مسئول انبار"}
	for first_name, last_name, gender, designation in (
		("علی", "رستمی", "Male", "انباردار"),
		("نرگس", "یوسفی", "Female", "صندوق‌دار"),
		("امیر", "صادقی", "Male", "تکنسین"),
		("زهرا", "نوری", "Female", "صندوق‌دار"),
	):
		designations[first_name] = designation
		frappe.get_doc({
			"doctype": "Employee", "first_name": first_name, "last_name": last_name, "company": COMPANY,
			"gender": gender, "date_of_birth": "1992-05-10", "date_of_joining": "2024-03-20", "status": "Active",
		}).insert()  # fmt: skip
	employees = []
	for first_name, designation in designations.items():
		if not frappe.db.exists("Designation", designation):
			frappe.get_doc({"doctype": "Designation", "designation_name": designation}).insert()
		if employee := frappe.db.get_value("Employee", {"company": COMPANY, "first_name": first_name}):
			frappe.db.set_value("Employee", employee, "designation", designation)
			employees.append(employee)

	today = getdate(nowdate())
	leave_type = "مرخصی استحقاقی"
	allocated = frappe.db.get_value("Leave Allocation", {"leave_type": leave_type, "docstatus": 1}, "employee")
	first = add_days(today, 1 - to_jalali(today)[2])
	saturday = getdate(add_days(first, -((getdate(first).weekday() - 5) % 7)))
	leave = add_days(saturday, 7 * ((today - saturday).days // 7 + 1) + 1)  # Sunday of next week
	if allocated:
		frappe.db.set_single_value("HR Settings", "leave_approver_mandatory_in_leave_application", 0)
		frappe.get_doc({
			"doctype": "Leave Application", "employee": allocated, "leave_type": leave_type, "company": COMPANY,
			"from_date": leave, "to_date": add_days(leave, 1), "status": "Approved", "posting_date": today,
			"follow_via_email": 0,
		}).insert().submit()  # fmt: skip
	for week in range(9):
		start = add_days(saturday, 7 * week)
		for index, employee in enumerate(employees):
			days = [(start, add_days(start, 5))]  # to Thursday
			if employee == allocated and start < getdate(leave) < getdate(add_days(start, 6)):
				days = [(start, start), (add_days(start, 3), add_days(start, 5))]
			for from_date, to_date in days:
				frappe.get_doc({
					"doctype": "Shift Assignment", "employee": employee, "company": COMPANY, "status": "Active",
					"shift_type": ("شیفت صبح", "شیفت عصر", "شیفت شب")[(index + week) % 3],
					"start_date": from_date, "end_date": to_date,
				}).insert().submit()  # fmt: skip


PROJECT = "راه‌اندازی شبکهٔ شعبهٔ اصفهان"
# subject, start and end in days from today, status, priority, progress, who does it
PROJECT_TASKS = [
	("بازدید و نقشهٔ کابل‌کشی", -72, -64, "Completed", "Medium", 100, 0),
	("خرید تجهیزات شبکه", -62, -48, "Completed", "High", 100, 1),
	("کابل‌کشی طبقهٔ اول", -46, -30, "Completed", "Medium", 100, 0),
	("کابل‌کشی طبقهٔ دوم", -29, -12, "Completed", "Medium", 100, 0),
	("نصب رک و سوییچ‌ها", -14, -3, "Working", "High", 60, 0),
	("راه‌اندازی سرور فایل", -4, 6, "Working", "High", 30, 1),
	("تنظیم فایروال و دسترسی‌ها", 5, 15, "Open", "Urgent", 0, None),
	("آموزش کارکنان شعبه", 16, 26, "Open", "Medium", 0, 1),
	("تحویل نهایی", 38, 40, "Open", "High", 0, None),
]


def _project(user, jalali_year):
	"""A project in progress: tasks, hours, a purchase, an invoice and a budget over a few months."""
	if frappe.db.exists("Project", {"project_name": PROJECT}):
		return
	today = getdate(nowdate())
	year_start = jalali_year_range(jalali_year)[0]

	def day(offset, booked=False):
		date = getdate(add_days(today, offset))
		return max(date, year_start) if booked else date  # the ledger has this fiscal year only

	frappe.get_doc({"doctype": "Item", "item_code": "SRV-NETWORK", "item_name": "خدمات و تجهیزات شبکه",
					"item_group": "خدمات", "stock_uom": "Nos", "is_stock_item": 0,
					"ir_stuff_id": "2720000114559"}).insert()  # fmt: skip
	project = frappe.get_doc({
		"doctype": "Project", "project_name": PROJECT, "company": COMPANY, "status": "Open",
		"customer": _party("Customer", "شرکت ساختمانی البرز"), "expected_start_date": day(-72),
		"expected_end_date": day(40), "estimated_costing": 900_000_000, "percent_complete_method": "Task Progress",
	}).insert()  # fmt: skip
	tasks = {}
	for subject, start, end, status, priority, progress, _who in PROJECT_TASKS:
		task = frappe.get_doc({
			"doctype": "Task", "subject": subject, "project": project.name, "company": COMPANY,
			"exp_start_date": day(start), "exp_end_date": day(end), "priority": priority, "progress": progress,
			"status": status, "completed_on": day(end) if status == "Completed" else None,
			"is_milestone": subject == "تحویل نهایی", "expected_time": 40,
		}).insert()  # fmt: skip
		tasks[subject] = task.name

	from frappe.desk.form.assign_to import add as assign

	for subject in ("نصب رک و سوییچ‌ها", "راه‌اندازی سرور فایل", "آموزش کارکنان شعبه"):
		assign({"doctype": "Task", "name": tasks[subject], "assign_to": [user], "description": subject})

	activity = "نصب و راه‌اندازی"
	frappe.get_doc({"doctype": "Activity Type", "activity_type": activity, "costing_rate": 1_800_000,
					"billing_rate": 4_000_000}).insert()  # fmt: skip
	workers = [
		frappe.db.get_value("Employee", {"company": COMPANY, "first_name": name}) for name in ("امیر", "رضا", "علی")
	]
	workers = [worker for worker in workers if worker]
	for subject, start, end, _status, _priority, progress, who in PROJECT_TASKS:
		if who is None or not progress or not workers:
			continue
		last = min(day(end), today)
		for index, date in enumerate((day(start, True), max(last, year_start))):
			frappe.get_doc({
				"doctype": "Timesheet", "company": COMPANY, "employee": workers[(who + index) % len(workers)],
				"time_logs": [{
					"activity_type": activity, "from_time": f"{date} 08:00:00", "hours": 8, "is_billable": 1,
					"billing_hours": 8, "project": project.name, "task": tasks[subject],
					"costing_rate": 1_800_000, "billing_rate": 4_000_000,
				}],
			}).insert().submit()  # fmt: skip

	arya = _party("Supplier", "بازرگانی آریا")
	for offset, rate in ((-52, 260_000_000), (-20, 140_000_000)):
		_invoice("Purchase Invoice", arya, (today - day(offset, True)).days, [("SRV-NETWORK", 1, rate)], 0, project.name)
	_invoice("Sales Invoice", project.customer, (today - day(-27, True)).days, [("SRV-NETWORK", 1, 620_000_000)], 0,
			 project.name)  # fmt: skip
	project.reload()
	project.update_costing()  # what is billed, on the Overview tab
	project.save()
	_project_budget(project.name, str(jalali_year))


def _project_budget(project, fiscal_year):
	from erpnext.accounts.doctype.budget.budget import Budget

	account = frappe.db.get_value(
		"GL Entry", {"project": project, "voucher_type": "Purchase Invoice", "debit": [">", 0], "account": ["like", "5%"]},
		"account",
	)  # fmt: skip
	if not account or not hasattr(Budget, "get_budget_periods"):  # version 15 has another kind of budget
		return
	frappe.get_doc({
		"doctype": "Budget", "company": COMPANY, "budget_against": "Project", "project": project,
		"account": account, "from_fiscal_year": fiscal_year, "to_fiscal_year": fiscal_year,
		"budget_amount": 600_000_000, "distribution_frequency": "Monthly", "distribute_equally": 1,
		"applicable_on_booking_actual_expenses": 1, "action_if_annual_budget_exceeded": "Ignore",
		"action_if_accumulated_monthly_budget_exceeded": "Ignore",
	}).insert().submit()  # fmt: skip


# workspaces of modules this demo has no sample data for
HIDDEN_MODULES = ["Manufacturing", "Quality Management", "Support", "CRM", "Website",
				  "Integrations", "ERPNext Integrations"]  # fmt: skip


def tune_user(user):
	"""Make the demo user's desk load faster (also run on its own on a running demo).

	A default workspace spares Frappe from checking every workspace to pick the page after login,
	and hiding unused modules leaves fewer workspaces to check when the desk loads.
	"""
	doc = frappe.get_doc("User", user)
	doc.default_workspace = "Home" if frappe.db.exists("Workspace", "Home") else None
	doc.set("block_modules", [{"module": m} for m in HIDDEN_MODULES if frappe.db.exists("Module Def", m)])
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
