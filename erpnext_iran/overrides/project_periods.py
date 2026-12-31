"""The months of a project's Costing tab (ERPNext 16), Jalali with "Jalali Periods in Reports" on.

ERPNext adds up cost, billing, the ledger and the budget of a project by month, keyed "2026-11".
apply() (run from before_request / before_job) makes the same keys of Jalali months, "1405-09"; what
steps from one key to the next works on both. The browser names them in js/project_overview.js.
The Overview tab has no months, only days, which that file writes in Jalali.
"""

import datetime
from functools import cached_property

import frappe
from frappe.query_builder.functions import Sum
from frappe.utils import flt, getdate

from erpnext_iran.overrides.budget_periods import by_jalali_month, is_spread_by_jalali_month
from erpnext_iran.overrides.trend_periods import JalaliDate, enabled, with_globals, wrap
from erpnext_iran.utils.jalali_periods import period_around

QUERIES = "erpnext.projects.doctype.project.costing.queries"
ACCOUNTS = "erpnext.projects.doctype.project.costing.accounts"

_applied = False


def apply(*args, **kwargs):
	"""Once per process."""
	global _applied
	if _applied:
		return
	_applied = True

	wrap(QUERIES, "sum_amount", _sum_amount)
	wrap(ACCOUNTS, "monthly", _monthly, "ProjectAccounts", needs="distribution_by_month")
	wrap(ACCOUNTS, "distribution_by_month", _distribution_by_month, "ProjectAccounts")
	wrap_property("ledger_rows", _ledger_rows)
	wrap_property("budget_spend", _budget_spend)


def wrap_property(name, make):
	"""wrap() for a cached_property of ProjectAccounts."""
	try:
		from erpnext.projects.doctype.project.costing.accounts import ProjectAccounts
	except ImportError:
		return
	original = vars(ProjectAccounts).get(name)
	if not isinstance(original, cached_property):
		return
	new = cached_property(make(original.func))
	new.__set_name__(ProjectAccounts, name)
	setattr(ProjectAccounts, name, new)


def month_key(date):
	return JalaliDate.of(date).strftime("%Y-%m")


def _sum_amount(original):
	def sum_amount(query, amount, posting_date=None, by_month=False):
		if not by_month or not enabled():
			return original(query, amount, posting_date, by_month)
		months = {}
		rows = query.select(posting_date.as_("day"), Sum(amount).as_("amount")).groupby(posting_date)
		for row in rows.run(as_dict=True):
			month = month_key(row.day)
			months[month] = months.get(month, 0.0) + flt(row.amount)
		return months

	return sum_amount


def _ledger_rows(original):
	"""ERPNext's query by day, then its rows added up by Jalali month."""

	def ledger_rows(self):
		if not enabled():
			return original(self)
		months = {}
		for row in with_globals(original, Extract=lambda _part, date: date)(self):
			year, month = month_key(row.year).split("-")
			total = months.setdefault(
				(row.account, year, month),
				frappe._dict(account=row.account, year=year, month=month, amount=0.0, entries=0),
			)
			total.amount += flt(row.amount)
			total.entries += row.entries
		return list(months.values())

	return ledger_rows


def _monthly(original):
	def monthly(self):
		if not enabled():
			return original(self)

		def text(date):
			return f"{month_key(date)}-01" if isinstance(date, datetime.date) else str(date)

		return with_globals(original, str=text)(self)

	return monthly


def _distribution_by_month(original):
	"""A budget still spread over Gregorian months is divided over the Jalali ones by days."""

	def distribution_by_month(self, budgets):
		if not enabled():
			return original(self, budgets)
		by_month = {}
		for name in budgets:
			budget = frappe.db.get_value("Budget", name, ["budget_start_date", "budget_end_date"], as_dict=True)
			rows = frappe.get_all(
				"Budget Distribution",
				filters={"parenttype": "Budget", "parent": name},
				fields=["start_date", "end_date", "amount"],
			)
			months = by_month.setdefault(name, {})
			for row in by_jalali_month(rows, budget):
				months[month_key(row.start_date)] = row.amount
		return by_month

	return distribution_by_month


def _budget_spend(original):
	"""What is spent to the end of this month, which is set against the budget to date."""

	def budget_spend(self):
		if not all(is_spread_by_jalali_month(budget["name"]) for budget in self.budgets.values()):
			return original(self)
		return with_globals(original, get_last_day=lambda date: period_around(getdate(date), 1)[1])(self)

	return budget_spend
