import frappe

app_name = "erpnext_iran"
app_title = "GreenLanCo ERP"
app_publisher = "GreenLanCo فانوس سبز ارتباطات"
app_description = "Iranian localization, compatible with ERPNext"
app_email = "support@greenlanco.ir"
app_license = "GPL-3.0"
required_apps = ["erpnext"]

# The tile on the apps screen: Frappe 16's desk opens there, and its sidebar of this app (cheques,
# legal books, reports) has no other way in from the menus. Frappe 16 moved /app to /desk.
add_to_apps_screen = [
	{
		"name": "erpnext_iran",
		"logo": "/assets/erpnext_iran/images/app-icon.svg?v=2",
		"title": app_title,
		"route": ("/app" if frappe.__version__.startswith("15.") else "/desk") + "/ir-cheque",
		"has_permission": "erpnext_iran.boot.check_app_permission",
	}
]

app_include_js = "erpnext_iran.bundle.js"
app_include_css = "erpnext_iran.bundle.css"

doctype_js = {
	"Company": "public/js/company.js",
	"Holiday List": "public/js/holiday_list.js",
	"Sales Invoice": "public/js/sales_invoice.js",
}

after_install = "erpnext_iran.install.after_install"
after_migrate = "erpnext_iran.install.after_migrate"
after_app_install = "erpnext_iran.install.after_app_install"
before_uninstall = "erpnext_iran.install.before_uninstall"

boot_session = "erpnext_iran.boot.boot_session"
update_website_context = "erpnext_iran.boot.update_website_context"

# Jalali-month periods in reports, dashboard charts and overviews (see overrides/)
before_request = [
	"erpnext_iran.overrides.report_periods.apply",
	"erpnext_iran.overrides.chart_periods.apply",
	"erpnext_iran.overrides.trend_periods.apply",
	"erpnext_iran.overrides.budget_periods.apply",
	"erpnext_iran.overrides.project_periods.apply",
	"erpnext_iran.overrides.amount_in_words.apply",
	"erpnext_iran.overrides.login_page.use_site_language",
]
before_job = [
	"erpnext_iran.overrides.report_periods.apply",
	"erpnext_iran.overrides.chart_periods.apply",
	"erpnext_iran.overrides.trend_periods.apply",
	"erpnext_iran.overrides.budget_periods.apply",
	"erpnext_iran.overrides.project_periods.apply",
	"erpnext_iran.overrides.amount_in_words.apply",
]

# Pages outside the desk: Frappe HR's employee app and shift roster, and the sign-in page
after_request = [
	"erpnext_iran.overrides.employee_app.add_assets",
	"erpnext_iran.overrides.login_page.add_look",
]

# send pending invoices to Moadian and follow their status (when automatic sending is on)
scheduler_events = {"cron": {"*/5 * * * *": ["erpnext_iran.moadian.sender.process_queue"]}}

doc_events = {
	"Customer": {
		"before_insert": "erpnext_iran.doc_events.party.normalize_names",
		"validate": "erpnext_iran.doc_events.party.validate_party",
	},
	"Supplier": {
		"before_insert": "erpnext_iran.doc_events.party.normalize_names",
		"validate": "erpnext_iran.doc_events.party.validate_party",
	},
	"Company": {
		"before_insert": "erpnext_iran.doc_events.party.normalize_names",
		"validate": "erpnext_iran.doc_events.party.validate_party",
	},
	"Item": {"validate": "erpnext_iran.doc_events.item.validate_item"},
	"Bank Account": {"validate": "erpnext_iran.doc_events.bank.validate_bank_account"},
	"Address": {"validate": "erpnext_iran.doc_events.address.validate_address"},
	# Iranian payroll (HRMS installed): parameters before HRMS calculates, insurance and tax after
	"Salary Slip": {
		"before_validate": "erpnext_iran.payroll.salary_slip.before_validate",
		"validate": "erpnext_iran.payroll.salary_slip.validate",
	},
	"Sales Invoice": {
		"validate": "erpnext_iran.doc_events.sales_invoice.validate",
		"on_submit": "erpnext_iran.doc_events.sales_invoice.on_submit",
		"before_cancel": "erpnext_iran.doc_events.sales_invoice.before_cancel",
		"on_cancel": "erpnext_iran.doc_events.sales_invoice.on_cancel",
	},
	# public demo only (site config erpnext_iran_demo_user): its guest user stays as it was set up
	"User": {"before_validate": "erpnext_iran.demo_site.protect_demo_user"},
}

override_whitelisted_methods = {
	"frappe.core.doctype.user.user.update_password": "erpnext_iran.demo_site.update_password",
	"hrms.api.roster.swap_shift": "erpnext_iran.overrides.roster.swap_shift",
}

jinja = {
	"methods": [
		"erpnext_iran.utils.jinja.jalali_date",
		"erpnext_iran.utils.jinja.persian_digits",
		"erpnext_iran.utils.jinja.amount_in_words_fa",
		"erpnext_iran.utils.jinja.ir_invoice_lines",
		"erpnext_iran.utils.jinja.ir_invoice_totals",
	],
	"filters": [
		"erpnext_iran.utils.jinja.jalali_date",
		"erpnext_iran.utils.jinja.persian_digits",
	],
}

# Frappe 16.60 and later: tools for agents made in Flow. Older versions ignore this hook.
flow_tools = [
	"erpnext_iran.ai.tools.jalali_calendar",
	"erpnext_iran.ai.tools.moadian_status",
	"erpnext_iran.ai.tools.cheques_due",
	"erpnext_iran.ai.tools.vat_summary",
	"erpnext_iran.ai.tools.payroll_totals",
]
