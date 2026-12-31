"""Jalali months and seasons in ERPNext's trend and analytics reports, and in the overview of a
customer or supplier.

Each of these cuts time into periods in its own code, with no hook. apply() (run from
before_request / before_job) puts wrappers around those functions. The amounts themselves are
grouped by Jalali period, not only the labels. With "Jalali Periods in Reports" off, everything
goes to ERPNext's own functions; weeks and fiscal years are always ERPNext's own. So is Budget
Variance: ERPNext spreads the budget itself over Gregorian months.

Where a report's code is right but for the calendar, the wrapper runs that same code with a
JalaliDate, a date whose months are Jalali (see with_globals()).
"""

import datetime
import functools
import importlib
import types

import frappe
from frappe import _
from frappe.utils import cstr, getdate

from erpnext_iran.utils.jalali import MONTH_NAMES, to_gregorian, to_jalali
from erpnext_iran.utils.jalali_periods import (
	add_jalali_months,
	jalali_periods,
	month_label,
	month_span_label,
	period_around,
	period_ranges,
	season_label,
)
from erpnext_iran.utils.settings import get_settings

MONTHS = {"Monthly": 1, "Quarterly": 3}  # the ranges these reports offer, besides weeks and years

TRENDS = "erpnext.controllers.trends"
TREND_REPORTS = (
	"erpnext.selling.report.quotation_trends.quotation_trends",
	"erpnext.selling.report.sales_order_trends.sales_order_trends",
	"erpnext.stock.report.delivery_note_trends.delivery_note_trends",
	"erpnext.accounts.report.sales_invoice_trends.sales_invoice_trends",
	"erpnext.buying.report.purchase_order_trends.purchase_order_trends",
	"erpnext.stock.report.purchase_receipt_trends.purchase_receipt_trends",
	"erpnext.accounts.report.purchase_invoice_trends.purchase_invoice_trends",
)
SALES_ANALYTICS = "erpnext.selling.report.sales_analytics.sales_analytics"  # Purchase Analytics too
ISSUE_ANALYTICS = "erpnext.support.report.issue_analytics.issue_analytics"
SALES_PIPELINE = "erpnext.crm.report.sales_pipeline_analytics.sales_pipeline_analytics"
CUSTOMER_ACQUISITION = (
	"erpnext.selling.report.customer_acquisition_and_loyalty.customer_acquisition_and_loyalty"
)
GROSS_PROFIT = "erpnext.accounts.report.gross_profit.gross_profit"
# These share the two functions of Stock Analytics
STOCK_REPORTS = (
	"erpnext.stock.report.stock_analytics.stock_analytics",
	"erpnext.manufacturing.report.production_analytics.production_analytics",
	"erpnext.manufacturing.report.work_order_summary.work_order_summary",
	"erpnext.manufacturing.report.job_card_summary.job_card_summary",
)
CUSTOMER_OVERVIEW = "erpnext.selling.doctype.customer.customer_overview"
SUPPLIER_OVERVIEW = "erpnext.buying.doctype.supplier.supplier_overview"

_applied = False


def apply(*args, **kwargs):
	"""Once per process."""
	global _applied
	if _applied:
		return
	_applied = True

	wrap(TRENDS, "period_wise_columns_query", _period_wise_columns_query)
	for report in TREND_REPORTS:
		wrap(report, "get_chart_data", _trend_chart)
	for report in STOCK_REPORTS:
		wrap(report, "get_period_date_ranges", _stock_ranges)
		wrap(report, "get_period", _stock_period)
	for report, name in ((SALES_ANALYTICS, "Analytics"), (ISSUE_ANALYTICS, "IssueAnalytics")):
		wrap(report, "get_period_date_ranges", _analytics_ranges, name)
		wrap(report, "get_period", _analytics_period, name)
	for method, make in PIPELINE_WRAPPERS.items():
		wrap(SALES_PIPELINE, method, make, "SalesPipelineAnalytics", needs="set_row_periods")
	wrap(CUSTOMER_ACQUISITION, "get_data_by_time", _customers_by_time)
	wrap(GROSS_PROFIT, "formatdate", _gross_profit_month)
	for module in (CUSTOMER_OVERVIEW, SUPPLIER_OVERVIEW):
		wrap(module, "resolve_period", _resolve_period)
		wrap(module, "trend", _overview_trend)


def wrap(module_name, function, make, class_name=None, needs=None):
	"""Replace a function of a module, or a method of its class, with make(original). A report this
	ERPNext does not have, or has written in another way, is left as it is."""
	try:
		owner = importlib.import_module(module_name)
	except ImportError:
		return
	if class_name:
		owner = getattr(owner, class_name, None)
	original = getattr(owner, function, None)
	if original is None or (needs and not hasattr(owner, needs)):
		return
	setattr(owner, function, functools.wraps(original)(make(original)))


def enabled():
	return bool(get_settings().jalali_report_periods)


# A date whose months are Jalali


class JalaliDate(datetime.date):
	"""Compares, adds days and is stored like any date. Only what ERPNext's code asks about its month
	differs: the first of the month, and the name or number that stands for it in a dict."""

	@classmethod
	def of(cls, value):
		value = getdate(value)
		return cls(value.year, value.month, value.day)

	def replace(self, **kwargs):
		if kwargs != {"day": 1}:
			raise NotImplementedError
		return self.of(period_around(self, 1)[0])

	def strftime(self, fmt):
		"""«1405-09» for every format: a key, not a label."""
		jy, jm, _jd = to_jalali(self)
		return f"{jy}-{jm:02d}"


def add_months(date, months):
	"""From the first of a Jalali month to the first of another."""
	jy, jm, _jd = to_jalali(date)
	return JalaliDate.of(to_gregorian(*add_jalali_months(jy, jm, months), 1))


def with_globals(function, **names):
	"""The same function, with other functions behind these names of its module."""
	function = unwrapped(function)
	copy = types.FunctionType(
		function.__code__,
		{**function.__globals__, **names},
		function.__name__,
		function.__defaults__,
		function.__closure__,
	)
	copy.__kwdefaults__ = function.__kwdefaults__
	return copy


def unwrapped(function):
	return getattr(function, "__wrapped__", function)


# Quotation, Order, Invoice, ... Trends


def _period_wise_columns_query(original):
	def period_wise_columns_query(filters, trans):
		period = filters.get("period")
		if period not in ("Monthly", "Quarterly", "Half-Yearly") or not enabled():
			return original(filters, trans)
		return with_globals(
			original,
			get_period_date_ranges=trend_ranges,
			get_period_wise_columns=functools.partial(trend_columns, filters.get("fiscal_year")),
		)(filters, trans)

	return period_wise_columns_query


def fiscal_year_dates(fiscal_year):
	dates = frappe.get_cached_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	return [getdate(date) for date in dates]


def trend_ranges(period, fiscal_year=None, year_start_date=None):
	months = {"Monthly": 1, "Quarterly": 3, "Half-Yearly": 6}[period]
	return [list(dates) for dates in jalali_periods(*fiscal_year_dates(fiscal_year), months)]


def trend_columns(fiscal_year, dates, period, columns):
	"""The year is in a label only when the fiscal year has parts of two Jalali years, where a month
	or season can come twice."""
	label = month_span_label(*dates, with_year=spans_jalali_years(fiscal_year))
	columns += [f"{label} ({_('Qty')}):Float:140", f"{label} ({_('Amt')}):Currency/currency:140"]


def spans_jalali_years(fiscal_year):
	start, end = fiscal_year_dates(fiscal_year)
	return to_jalali(start)[0] != to_jalali(end)[0]


def _trend_chart(original):
	"""ERPNext takes " (Amt)" off a column to label the chart, but not its translation."""

	def get_chart_data(*args, **kwargs):
		chart = original(*args, **kwargs)
		if chart and enabled():
			suffix = f" ({_('Amt')})"
			chart["data"]["labels"] = [label.removesuffix(suffix) for label in chart["data"]["labels"]]
		return chart

	return get_chart_data


# Sales, Purchase, Issue, Stock and Production Analytics


def period_label(date, period):
	return {"Monthly": month_label, "Quarterly": season_label}[period](getdate(date))


def _analytics_ranges(original):
	def get_period_date_ranges(self):
		original(self)
		if self.filters.range in MONTHS and enabled():
			ranges = period_ranges(
				getdate(self.filters.from_date), getdate(self.filters.to_date), MONTHS[self.filters.range]
			)
			self.periodic_daterange = [end for _start, end in ranges]

	return get_period_date_ranges


def _analytics_period(original):
	def get_period(self, date):
		if self.filters.range in MONTHS and enabled():
			return period_label(date, self.filters.range)
		return original(self, date)

	return get_period


def _stock_ranges(original):
	def get_period_date_ranges(filters):
		if filters.range in MONTHS and enabled():
			from_date, to_date = getdate(filters.from_date), getdate(filters.to_date)
			return [list(dates) for dates in period_ranges(from_date, to_date, MONTHS[filters.range])]
		return original(filters)

	return get_period_date_ranges


def _stock_period(original):
	def get_period(date, filters):
		if filters.range in MONTHS and enabled():
			return period_label(date, filters.range)
		return original(date, filters)

	return get_period


# Sales Pipeline Analytics


def _pipeline_fields(original):
	"""The database groups opportunities by day, in place of a Gregorian month."""

	def get_fields(self):
		original(self)
		if not enabled():
			return
		if hasattr(self, "period_expressions"):  # version 16
			day = frappe.qb.DocType("Opportunity").expected_closing
			self.period_expressions = [day]
			self.period_fields = [day.as_("period")]
		else:
			self.group_by_period = "expected_closing"
			self.period_fields = ["expected_closing as period"]

	return get_fields


def pipeline_months(report):
	return MONTHS["Monthly" if report.filters.get("range") == "Monthly" else "Quarterly"]


def pipeline_period(report, date):
	start = period_around(getdate(date), pipeline_months(report))[0]
	label = period_label(start, "Monthly" if pipeline_months(report) == 1 else "Quarterly")
	jy, jm, _jd = to_jalali(start)
	return {"fieldname": f"j{jy}_{jm:02d}", "label": label}


def _pipeline_periods(original):
	def get_periods(self):
		if not enabled():
			return original(self)
		from_date, to_date = getdate(self.filters.from_date), getdate(self.filters.to_date)
		ranges = period_ranges(from_date, to_date, pipeline_months(self))
		return [pipeline_period(self, end) for _start, end in ranges]

	return get_periods


def _pipeline_row_periods(original):
	def set_row_periods(self):
		if not enabled():
			return original(self)
		for row in self.query_result:
			row.period = pipeline_period(self, row.period)["fieldname"]

	return set_row_periods


PIPELINE_WRAPPERS = {
	"get_fields": _pipeline_fields,
	"get_periods": _pipeline_periods,
	"set_row_periods": _pipeline_row_periods,
}


# Customer Acquisition and Loyalty, Gross Profit


def _customers_by_time(original):
	def get_data_by_time(filters, common_columns):
		if not enabled():
			return original(filters, common_columns)
		columns = [
			{"label": _("Year"), "fieldname": "year", "fieldtype": "Data", "width": 100},
			{"label": _("Month"), "fieldname": "month", "fieldtype": "Data", "width": 100},
			*common_columns,
		]
		get_customer_stats = original.__globals__["get_customer_stats"]
		stats = with_globals(get_customer_stats, getdate=JalaliDate.of)(filters)

		rows = []
		for _start, end in period_ranges(
			getdate(filters.get("from_date")), getdate(filters.get("to_date")), 1
		):
			jy, jm, _jd = to_jalali(end)
			month = stats.get(f"{jy}-{jm:02d}") or {"new": [0, 0.0], "repeat": [0, 0.0]}
			new, repeat = month["new"], month["repeat"]
			rows.append(
				{
					"year": cstr(jy),
					"month": MONTH_NAMES[jm - 1],
					"new_customers": new[0],
					"repeat_customers": repeat[0],
					"total": new[0] + repeat[0],
					"new_customer_revenue": new[1],
					"repeat_customer_revenue": repeat[1],
					"total_revenue": new[1] + repeat[1],
				}
			)
		return columns, rows

	return get_data_by_time


def _gross_profit_month(original):
	"""The report groups invoices by this label."""

	def formatdate(date=None, format_string=None, *args, **kwargs):
		if format_string == "MMM YYYY" and date and enabled():
			return month_label(getdate(date))
		return original(date, format_string, *args, **kwargs)

	return formatdate


# The overview of a customer or supplier (version 16)


def _resolve_period(original):
	def resolve_period(period, company, as_of):
		if period == "This Quarter" and enabled():
			return period_around(as_of, 3)[0], as_of
		if period == "Last 12 Months" and enabled():
			return getdate(add_months(as_of, -11).isoformat()), as_of
		return original(period, company, as_of)

	return resolve_period


def _overview_trend(original):
	def trend(party, company, from_date, to_date, *args):
		if not enabled():
			return original(party, company, from_date, to_date, *args)
		args = [JalaliDate.of(arg) if isinstance(arg, datetime.date) else arg for arg in args]  # as_of
		names = {"getdate": JalaliDate.of, "add_months": add_months}
		if monthly := original.__globals__.get("monthly"):
			names["monthly"] = with_globals(monthly, getdate=JalaliDate.of)
		return with_globals(original, **names)(party, company, from_date, to_date, *args)

	return trend
