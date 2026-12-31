import json

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from erpnext_iran.overrides.chart_periods import clear_chart_cache
from erpnext_iran.payroll.setup import ensure_payroll_years
from erpnext_iran.setup.custom_fields import delete_custom_fields, setup_custom_fields

# Persian names for the Rial and the currencies Iranian businesses deal in most. Stored in the
# Currency custom field ir_local_name, which currency pickers search and show under the code.
CURRENCY_NAMES_FA = {
	"IRR": "ریال ایران",
	"USD": "دلار آمریکا",
	"EUR": "یورو",
	"GBP": "پوند انگلیس",
	"AED": "درهم امارات",
	"CNY": "یوان چین",
	"TRY": "لیر ترکیه",
	"IQD": "دینار عراق",
	"AFN": "افغانی افغانستان",
	"RUB": "روبل روسیه",
	"INR": "روپیه هند",
	"PKR": "روپیه پاکستان",
	"JPY": "ین ژاپن",
	"KRW": "وون کره جنوبی",
	"CHF": "فرانک سوئیس",
	"CAD": "دلار کانادا",
	"AUD": "دلار استرالیا",
	"SAR": "ریال عربستان",
	"QAR": "ریال قطر",
	"OMR": "ریال عمان",
	"KWD": "دینار کویت",
	"BHD": "دینار بحرین",
	"AMD": "درام ارمنستان",
	"AZN": "منات آذربایجان",
	"TMT": "منات ترکمنستان",
	"MYR": "رینگیت مالزی",
}


# Records that come with ERPNext in English and are chosen from a list, like the units and the modes of
# payment, but that ERPNext does not show in the user's language
TRANSLATED_RECORDS = ("Account Category", "Financial Report Template", "Share Type", "Warehouse Type")


def after_install():
	setup_custom_fields()
	setup_currency()
	setup_currency_names()
	setup_translated_records()
	ensure_payroll_years()


def after_migrate():
	setup_custom_fields()
	setup_currency_names()
	setup_translated_records()
	ensure_payroll_years()
	keep_translations_last()
	clear_chart_cache()


def after_app_install(app):
	keep_translations_last()


def keep_translations_last():
	"""Translations apply in install order: an app installed after this one (Frappe HR) would
	replace our corrections with its own machine-made ones."""
	apps = frappe.get_installed_apps()
	if "erpnext_iran" in apps and apps[-1] != "erpnext_iran":
		apps.remove("erpnext_iran")
		apps.append("erpnext_iran")
		frappe.db.set_global("installed_apps", json.dumps(apps))
		frappe.db.commit()
		frappe.clear_cache()


def before_uninstall():
	frappe.db.delete("Property Setter", {"doc_type": "Currency", "property": "search_fields", "value": "ir_local_name"})
	frappe.db.delete(
		"Property Setter", {"doc_type": ["in", TRANSLATED_RECORDS], "property": "translated_doctype", "value": "1"}
	)
	delete_custom_fields()


def setup_currency():
	"""Rial has no fractional unit in practice; show it as 1,234,567. Install time only, so a
	format the user changes later is kept."""
	if not frappe.db.exists("Currency", "IRR"):
		frappe.get_doc(
			{"doctype": "Currency", "currency_name": "IRR", "symbol": "﷼", "enabled": 1}
		).insert(ignore_permissions=True)
	frappe.db.set_value(
		"Currency",
		"IRR",
		{
			"enabled": 1,
			"fraction": "",
			"fraction_units": 0,
			"smallest_currency_fraction_value": 0,
			"number_format": "#,###",
			"symbol_on_right": 1,
		},
	)


def setup_currency_names():
	"""Keep the Rial enabled, fill empty Persian names and let currency pickers search them."""
	if frappe.db.exists("Currency", "IRR"):
		frappe.db.set_value("Currency", "IRR", "enabled", 1)
	for code, name in CURRENCY_NAMES_FA.items():
		if frappe.db.exists("Currency", code) and not frappe.db.get_value("Currency", code, "ir_local_name"):
			frappe.db.set_value("Currency", code, "ir_local_name", name, update_modified=False)
	make_property_setter("Currency", None, "search_fields", "ir_local_name", "Data", for_doctype=True)
	frappe.clear_cache(doctype="Currency")


def setup_translated_records():
	"""Show these records in Persian in link fields and lists; their names stay as they are."""
	for doctype in TRANSLATED_RECORDS:
		if frappe.db.exists("DocType", doctype) and not frappe.get_meta(doctype).translated_doctype:
			make_property_setter(doctype, None, "translated_doctype", "1", "Check", for_doctype=True)
			frappe.clear_cache(doctype=doctype)
