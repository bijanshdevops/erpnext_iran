"""Budgets by Jalali month (ERPNext 16).

ERPNext spreads a budget over Gregorian months from the first day of the month its fiscal year
starts in: for a year from 1 Farvardin that is 13 rows from 1 March, the first before the year. The
monthly limit is added up from these rows. apply() (run from before_request / before_job) spreads
new budgets over Jalali months instead, and makes Budget Variance add up the same months.

Only for fiscal years made of whole Jalali months, and with "Jalali Periods in Reports" on. A budget
that has its rows keeps them, until it is revised. The report divides old rows over the Jalali
months by days. Version 15 has another kind of budget and is left as it is.
"""

import frappe
from frappe import _, scrub
from frappe.utils import flt, getdate

from erpnext_iran.overrides.trend_periods import (
	JalaliDate,
	enabled,
	fiscal_year_dates,
	unwrapped,
	with_globals,
	wrap,
)
from erpnext_iran.utils.jalali import MONTH_NAMES, to_jalali
from erpnext_iran.utils.jalali_periods import ONE_DAY, jalali_periods, period_around, period_ranges

BUDGET = "erpnext.accounts.doctype.budget.budget"
BUDGET_VARIANCE = "erpnext.accounts.report.budget_variance_report.budget_variance_report"
PROJECT_BUDGETS = "erpnext.projects.doctype.project.costing.budgets"
MONTHS = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6, "Yearly": 12}

_applied = False


def apply(*args, **kwargs):
	"""Once per process."""
	global _applied
	if _applied:
		return
	_applied = True

	wrap(BUDGET, "get_budget_periods", _budget_periods, "Budget")
	wrap(BUDGET, "validate_budget_records", _validate_budget_records, needs="get_accumulated_monthly_budget")
	wrap(PROJECT_BUDGETS, "monthly_budget_to_date", _monthly_budget_to_date)
	for function, make in REPORT_WRAPPERS.items():
		wrap(BUDGET_VARIANCE, function, make, needs="build_budget_map")


def whole_months(start, end):
	"""Whether start..end is made of whole Jalali months."""
	return to_jalali(getdate(start))[2] == 1 and to_jalali(getdate(end) + ONE_DAY)[2] == 1


# The budget and its limits


def _budget_periods(original):
	def get_budget_periods(self):
		start, end = getdate(self.budget_start_date), getdate(self.budget_end_date)
		if not enabled() or not whole_months(start, end):
			return original(self)
		return jalali_periods(start, end, MONTHS.get(self.distribution_frequency, 1))

	return get_budget_periods


def _validate_budget_records(original):
	"""The older budget controller compares the limit to the end of this month with the expense to
	the end of this month. (The new one counts the expense of the whole year.)"""

	def validate_budget_records(params, budget_records, expense_amount):
		run = original
		if all(is_spread_by_jalali_month(budget.name) for budget in budget_records):
			run = with_globals(original, get_last_day=lambda date: period_around(getdate(date), 1)[1])
		return run(params, budget_records, expense_amount)

	return validate_budget_records


def is_spread_by_jalali_month(budget):
	rows = frappe.get_all(
		"Budget Distribution", filters={"parent": budget}, fields=["start_date", "end_date"], limit=2
	)
	return bool(rows) and all(whole_months(row.start_date, row.end_date) for row in rows)


def _monthly_budget_to_date(original):
	"""On the Budget tab of a project. ERPNext takes the rows that start in this Gregorian month or
	before, so in the first days of April also the one from 21 April."""

	def monthly_budget_to_date(budget):
		if not is_spread_by_jalali_month(budget["name"]):
			if enabled():  # its months were made Jalali for the chart (overrides/project_periods.py)
				budget = {**budget, "by_month": gregorian_months(budget["name"])}
			return original(budget)
		from erpnext.accounts.doctype.budget.budget import get_accumulated_monthly_budget

		return get_accumulated_monthly_budget(budget["name"], getdate())

	return monthly_budget_to_date


def gregorian_months(budget):
	months = {}
	for row in frappe.get_all(
		"Budget Distribution", filters={"parent": budget}, fields=["start_date", "amount"]
	):
		month = str(row.start_date)[:7]
		months[month] = months.get(month, 0) + flt(row.amount)
	return months


# Budget Variance
#
# ERPNext finds the amounts of a month by its name, in English from Python and the database but in
# the user's language from formatdate(); and it finds columns by the English start of a name it has
# translated. So in Persian the report is empty but for the names of the accounts. Below a Jalali
# month is «1405-09», any other month has its English name, and columns are found in any language.


def month_key(date, fiscal_year):
	date = getdate(date)
	if enabled() and whole_months(*fiscal_year_dates(fiscal_year)):
		date = JalaliDate.of(date)
	return date.strftime("%B")


def _report_ranges(original):
	def get_period_date_ranges(period, fiscal_year=None, year_start_date=None):
		dates = fiscal_year_dates(fiscal_year)
		if period == "Yearly" or not enabled() or not whole_months(*dates):
			return original(period, fiscal_year, year_start_date)
		return [list(days) for days in jalali_periods(*dates, MONTHS[period])]

	return get_period_date_ranges


def _months_between(original):
	def get_months_between(from_date, to_date):
		if enabled() and whole_months(from_date, to_date):
			return [
				JalaliDate.of(end).strftime("%B")
				for _start, end in period_ranges(getdate(from_date), getdate(to_date), 1)
			]
		# ERPNext's own, but with the names that build_budget_map() uses
		return with_globals(original, formatdate=lambda date, _format: getdate(date).strftime("%B"))(
			from_date, to_date
		)

	return get_months_between


def _month_name(original):
	"""In the title of a column: the first or last day of a period."""

	def formatdate(date=None, format_string=None, *args, **kwargs):
		if format_string == "MMM" and date and enabled():
			date = getdate(date)
			if to_jalali(date)[2] == 1 or to_jalali(date + ONE_DAY)[2] == 1:
				return MONTH_NAMES[to_jalali(date)[1] - 1]
		return original(date, format_string, *args, **kwargs)

	return formatdate


def _budget_map(original):
	def build_budget_map(budget_records, filters):
		names = original.__globals__
		years = [year for (year,) in unwrapped(names["get_fiscal_years"])(filters)]

		def fiscal_year_of(date):
			"""One of the years of the report, where years of two companies overlap."""
			for year in years:
				start, end = fiscal_year_dates(year)
				if start <= getdate(date) <= end:
					return [year]
			return names["get_fiscal_year"](date)

		transactions = with_globals(
			names["get_actual_transactions"], CustomFunction=lambda _name, _params: lambda field: field
		)

		def get_actual_transactions(*args):
			found = transactions(*args)
			for rows in found.values():
				for row in rows:
					row.month_name = month_key(row.month_name, row.fiscal_year)
			return found

		def get_budget_distributions(budget):
			rows = names["get_budget_distributions"](budget)
			if not enabled() or not whole_months(budget.budget_start_date, budget.budget_end_date):
				return rows
			return by_jalali_month(rows, budget)

		def get_months_in_range(start_date, end_date):
			if isinstance(start_date, JalaliDate):
				return [start_date]
			return names["get_months_in_range"](start_date, end_date)

		return with_globals(
			original,
			get_fiscal_year=fiscal_year_of,
			get_actual_transactions=get_actual_transactions,
			get_budget_distributions=get_budget_distributions,
			get_months_in_range=get_months_in_range,
		)(budget_records, filters)

	return build_budget_map


def by_jalali_month(rows, budget):
	"""The rows of a budget as one row for each Jalali month (the report adds the expense of a month
	once for each row it finds). Whole months get equal parts of a row, as ERPNext divides a quarter;
	a row of Gregorian months is divided by days."""
	months = {}
	for row in rows:
		if not row.start_date or not row.end_date:
			continue
		start = max(getdate(row.start_date), getdate(budget.budget_start_date))  # 1 March, see above
		end = min(getdate(row.end_date), getdate(budget.budget_end_date))
		parts = jalali_periods(start, end, 1)
		whole = whole_months(start, end)
		weights = [1 if whole else (last - first).days + 1 for first, last in parts]
		for (first, _last), weight in zip(parts, weights, strict=True):
			month = period_around(first, 1)
			months[month] = months.get(month, 0) + flt(row.amount) * weight / sum(weights)
	return [
		frappe._dict(start_date=JalaliDate.of(start), end_date=end, amount=amount)
		for (start, end), amount in sorted(months.items())
	]


def _report_columns(original):
	"""The rows have the totals under English names."""

	def get_columns(filters):
		columns = original(filters)
		totals = {_(label): scrub(label) for label in ("Total Budget", "Total Actual", "Total Variance")}
		for column in columns:
			column["fieldname"] = totals.get(column["label"], column["fieldname"])
			if "(" in column["label"]:
				column["width"] = 175  # for «بودجه (اردیبهشت) 1405»
		return columns

	return get_columns


def _report_chart(original):
	def build_comparison_chart_data(filters, columns, data):
		english = {}
		for column in columns:
			for word in ("Budget", "Actual"):
				if column["fieldname"].startswith(f"{scrub(_(word))}_") and column["fieldtype"] == "Float":
					english[column["fieldname"]] = f"{word.lower()}_{column['fieldname']}"
		chart = original(
			filters,
			[
				{
					**column,
					"fieldname": english.get(column["fieldname"], column["fieldname"]),
					"label": column["label"].replace(_("Budget"), "").strip(),
				}
				for column in columns
			],
			[{english.get(key, key): value for key, value in row.items()} for row in data],
		)
		if chart:  # «(آذر) 1405», what is left of a column's title
			chart["data"]["labels"] = [
				label.replace("(", "").replace(")", "") for label in chart["data"]["labels"]
			]
		return chart

	return build_comparison_chart_data


REPORT_WRAPPERS = {
	"get_period_date_ranges": _report_ranges,
	"get_months_between": _months_between,
	"formatdate": _month_name,
	"get_columns": _report_columns,
	"build_comparison_chart_data": _report_chart,
	"build_budget_map": _budget_map,
}
