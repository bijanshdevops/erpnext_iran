"""Jalali months, seasons and years in dashboard charts over time.

Frappe groups such a chart by Gregorian month (quarter, year) and has no hook for it. apply() (run
from before_request / before_job) replaces the period helpers in the modules that build these
charts. The data itself is grouped by Jalali period, not only its labels: «آذر» is not December.

Only those modules are changed, not frappe.utils.dateutils, which reports with their own Gregorian
grouping use too. With "Jalali Periods in Reports" off, everything goes to Frappe's own functions.
"""

import importlib

import frappe
from frappe.utils import getdate

from erpnext_iran.utils.jalali_periods import (
	ONE_DAY,
	day_label,
	month_label,
	period_around,
	season_label,
	year_label,
)
from erpnext_iran.utils.settings import get_settings

DASHBOARD_CHART = "frappe.desk.doctype.dashboard_chart.dashboard_chart"
CHART_MODULES = (
	DASHBOARD_CHART,
	"erpnext.accounts.dashboard_chart_source.account_balance_timeline.account_balance_timeline",
	"hrms.hr.dashboard_chart_source.hiring_vs_attrition_count.hiring_vs_attrition_count",
)
MONTHS = {"Monthly": 1, "Quarterly": 3, "Yearly": 12}

_original = {}  # module name -> {function name: Frappe's or the module's own function}


def apply(*args, **kwargs):
	"""Once per process."""
	if _original:
		return
	for name in CHART_MODULES:
		try:
			module = importlib.import_module(name)
		except ImportError:  # Frappe HR is optional
			continue
		_original[name] = {}
		for function, make in WRAPPERS.items():
			if hasattr(module, function):
				_original[name][function] = original = getattr(module, function)
				setattr(module, function, make(original))


def enabled():
	return bool(get_settings().jalali_report_periods)


def clear_chart_cache():
	"""Charts keep their last result until they are refreshed."""
	frappe.cache.delete_keys("chart-data:")


def period_beginning(date, timegrain):
	return period_around(getdate(date), MONTHS[timegrain])[0]


def period_ending(date, timegrain):
	return period_around(getdate(date), MONTHS[timegrain])[1]


def period_dates(from_date, to_date, timegrain):
	"""The last day of each Jalali period from from_date's to to_date's. (Frappe steps by adding a
	Gregorian month, which can jump over a 30-day Jalali one.)"""
	to_date = getdate(to_date)
	dates = [period_ending(from_date, timegrain)]
	while dates[-1] < to_date:
		dates.append(period_ending(dates[-1] + ONE_DAY, timegrain))
	return dates


def period_label(date, timegrain):
	date = getdate(date)
	return {"Monthly": month_label, "Quarterly": season_label}.get(timegrain, day_label)(date)


def _get_period(original):
	def get_period(date, interval="Monthly"):
		if not enabled():
			return original(date, interval)
		if interval == "Yearly":
			return year_label(getdate(date), getdate(date))
		return period_label(date, interval)

	return get_period


def _get_period_beginning(original):
	def get_period_beginning(date, timegrain, *args, **kwargs):
		if timegrain in MONTHS and enabled():
			return period_beginning(date, timegrain)
		return original(date, timegrain, *args, **kwargs)

	return get_period_beginning


def _get_period_ending(original):
	def get_period_ending(date, timegrain):
		if timegrain in MONTHS and enabled():
			return period_ending(date, timegrain)
		return original(date, timegrain)

	return get_period_ending


def _get_dates_from_timegrain(original):
	def get_dates_from_timegrain(from_date, to_date, timegrain="Daily"):
		if timegrain in MONTHS and enabled():
			return period_dates(from_date, to_date, timegrain)
		return original(from_date, to_date, timegrain)

	return get_dates_from_timegrain


def _format_date(original):
	"""Dashboard Chart formats the day it gets from get_period(), which is a Jalali label here."""

	def format_date(value=None, *args, **kwargs):
		return value if enabled() else original(value, *args, **kwargs)

	return format_date


def _formatdate(original):
	def formatdate(value=None, *args, **kwargs):
		return day_label(getdate(value)) if value and enabled() else original(value, *args, **kwargs)

	return formatdate


def _get_chart_config(original):
	def get_chart_config(*args, **kwargs):
		config = original(*args, **kwargs)
		if enabled():
			# Frappe 16 draws the axis from these, with Gregorian names, instead of from the labels
			config.pop("dates", None)
		return config

	return get_chart_config


WRAPPERS = {
	"get_period": _get_period,
	"get_period_beginning": _get_period_beginning,
	"get_period_ending": _get_period_ending,
	"get_dates_from_timegrain": _get_dates_from_timegrain,
	"format_date": _format_date,
	"formatdate": _formatdate,
	"get_chart_config": _get_chart_config,
}
