"""Amounts in words in Persian order: «دویست و نود و هفت میلیون ریال». Frappe writes the currency code
before the number («فقط IRR دویست و نود و هفت میلیون.»), an order no translation can change.
"""

import sys

import frappe
from frappe.utils import data

from erpnext_iran.utils.persian import number_to_words

_original = data.money_in_words


def money_in_words(number, main_currency=None, fraction_currency=None):
	if frappe.local.lang != "fa":
		return _original(number, main_currency, fraction_currency)
	try:
		amount = float(number)
	except (TypeError, ValueError):
		return _original(number, main_currency, fraction_currency)
	currency = main_currency or frappe.db.get_default("currency")
	if not currency or amount < 0 or (currency != "IRR" and amount != int(amount)):
		return _original(number, main_currency, fraction_currency)  # cents and the like
	return f"{number_to_words(round(amount))} {_name(currency)}"


def _name(currency):
	if currency == "IRR":
		return "ریال"
	return frappe.db.get_value("Currency", currency, "ir_local_name", cache=True) or currency


def apply(*args, **kwargs):
	"""ERPNext imports the function when it needs it, Frappe HR once: replace it in both places."""
	if data.money_in_words is money_in_words:
		slip = sys.modules.get("hrms.payroll.doctype.salary_slip.salary_slip")
		if slip and slip.money_in_words is _original:
			slip.money_in_words = money_in_words
		return
	data.money_in_words = frappe.utils.money_in_words = money_in_words
	apply()
