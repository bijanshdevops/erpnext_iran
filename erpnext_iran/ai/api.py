"""Read-only questions an AI assistant asks about Iranian accounting data.

Frappe 16's assistant (Flow) and its MCP server find these as whitelisted functions, and run them
without asking the user because `frappe.read_only()` marks them as reads. `skills/iran-accounting`
at the root of the app tells the assistant when to use which; `ai/tools.py` offers the same
functions to agents made in the desk. Nothing here needs Flow, so on ERPNext 15 they are plain APIs.

Every function shows only what the user could open in the desk: lists go through get_list, totals
through the app's own reports with their roles. Answers carry no national IDs, and payroll only as
company totals, since the model may run outside the site.
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, getdate

from erpnext_iran.utils.jalali import MONTH_NAMES, format_jalali, to_jalali
from erpnext_iran.utils.jalali_periods import SEASONS, add_jalali_months, period_range

SEASON_NAMES = {"Spring": "بهار", "Summer": "تابستان", "Autumn": "پاییز", "Winter": "زمستان"}
CHEQUE_OPEN = ("Received", "Deposited", "Issued")
MOADIAN_PROBLEMS = ("Rejected", "Cancellation Rejected")
MAX_ROWS = 100


@frappe.whitelist()
@frappe.read_only()
def jalali_calendar(jalali_year: int | None = None, period: str | None = None) -> dict:
	"""Jalali (Persian) calendar: today, and the Gregorian start and end of Jalali periods.

	Records store Gregorian dates, so use this before filtering by a Jalali month, season or year.
	Returns today and this/last month, season and year. For any other period pass `jalali_year`
	(such as 1405) and `period`: a month number "1" to "12", "Spring", "Summer", "Autumn", "Winter"
	or "Whole Year".
	"""
	today = getdate()
	year, month, _day = to_jalali(today)
	last_month_year, last_month = add_jalali_months(year, month, -1)
	season = (month - 1) // 3
	names = list(SEASONS)
	result = {
		"today": {"date": str(today), "jalali": format_jalali(today), "text": format_jalali(today, "%A %-d %B %Y")},
		"this_month": _period(year, str(month)),
		"last_month": _period(last_month_year, str(last_month)),
		"this_season": _period(year, names[season]),
		"last_season": _period(year if season else year - 1, names[season - 1]),
		"this_year": _period(year, "Whole Year"),
		"last_year": _period(year - 1, "Whole Year"),
	}
	if jalali_year or period:
		result["requested"] = _period(cint(jalali_year) or year, _valid_period(period))
	return result


@frappe.whitelist()
@frappe.read_only()
def moadian_status(
	company: str | None = None,
	status: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	limit: int = 20,
) -> dict:
	"""Where sales invoices stand in Moadian (سامانه مودیان, the tax organization's system).

	Returns the number and total of invoices in each status, and up to `limit` invoices with the
	organization's messages. `status` picks one: Pending, Sent, Accepted, Rejected, Corrected,
	Cancellation Pending, Cancellation Sent, Cancelled, Cancellation Rejected. Without it the listed
	invoices are the rejected ones, which need someone's attention. Dates are Gregorian.
	"""
	company = _company(company)
	filters = {"company": company, "docstatus": ["in", [1, 2]], "ir_moadian_status": ["is", "set"]}
	_date_filter(filters, "posting_date", from_date, to_date)
	invoices = frappe.get_list(
		"Sales Invoice",
		filters=filters,
		fields=["name", "customer_name", "posting_date", "base_grand_total", "ir_moadian_status", "ir_moadian_error"],
		order_by="posting_date desc, name desc",
		limit_page_length=0,
	)
	wanted = (status,) if status else MOADIAN_PROBLEMS
	listed = [inv for inv in invoices if inv.ir_moadian_status in wanted]
	return {
		"company": company,
		"currency": _currency(company),
		"by_status": _totals(invoices, "ir_moadian_status", "base_grand_total"),
		"listed_statuses": list(wanted),
		"total": len(listed),
		"invoices": [
			{
				"name": inv.name,
				"customer": inv.customer_name,
				"date": str(inv.posting_date),
				"jalali_date": format_jalali(inv.posting_date),
				"amount": flt(inv.base_grand_total),
				"status": inv.ir_moadian_status,
				"messages": inv.ir_moadian_error or "",
			}
			for inv in listed[: _limit(limit)]
		],
	}


@frappe.whitelist()
@frappe.read_only()
def cheques_due(
	company: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	cheque_type: str | None = None,
	status: str = "Open",
	limit: int = 50,
) -> dict:
	"""Cheques (چک) by due date, with totals: what is to be collected and what is to be paid.

	`status` "Open" means cheques not settled yet (Received, Deposited, Issued); or pass one status,
	such as Bounced or Cleared, or "All". `cheque_type` is Received (from customers) or Issued (to
	suppliers); without it both. Dates are Gregorian and filter the due date; without `from_date`
	overdue cheques are included, with a negative `days_to_due`.
	"""
	company = _company(company)
	filters = {"company": company, "docstatus": 1}
	if status == "Open":
		filters["status"] = ["in", CHEQUE_OPEN]
	elif status and status != "All":
		filters["status"] = status
	if cheque_type:
		filters["cheque_type"] = cheque_type
	_date_filter(filters, "due_date", from_date, to_date)
	cheques = frappe.get_list(
		"IR Cheque",
		filters=filters,
		fields=["name", "cheque_type", "party_name", "bank", "due_date", "amount", "status"],
		order_by="due_date, name",
		limit_page_length=0,
	)
	today = getdate()
	return {
		"company": company,
		"currency": _currency(company),
		"by_type": _totals(cheques, "cheque_type", "amount"),
		"by_status": _totals(cheques, "status", "amount"),
		"total": len(cheques),
		"cheques": [
			{
				"name": cheque.name,
				"type": cheque.cheque_type,
				"party": cheque.party_name,
				"bank": cheque.bank,
				"due_date": str(cheque.due_date),
				"jalali_due_date": format_jalali(cheque.due_date),
				"days_to_due": date_diff(cheque.due_date, today) if cheque.status in CHEQUE_OPEN else None,
				"amount": flt(cheque.amount),
				"status": cheque.status,
			}
			for cheque in cheques[: _limit(limit)]
		],
	}


@frappe.whitelist()
@frappe.read_only()
def vat_summary(jalali_year: int | None = None, season: str | None = None, company: str | None = None) -> dict:
	"""VAT (مالیات بر ارزش افزوده) of a Jalali season or year: sales, purchases and what is payable.

	`season` is Spring, Summer, Autumn, Winter or "Whole Year"; without it, the current season.
	The figures are those of the report IR VAT Return, which also checks them against the ledger:
	tell the user when `ledger_difference` is not 0.
	"""
	company = _company(company)
	year, month, _day = to_jalali(getdate())
	year = cint(jalali_year) or year
	season = _valid_period(season or list(SEASONS)[(month - 1) // 3], allowed=[*SEASONS, "Whole Year"])
	rows = _report("IR VAT Return", {"company": company, "jalali_year": year, "season": season, "view": "Summary"})
	lines = [
		{"line": row["description"], "amount": row.get("base_amount"), "vat": row.get("vat_amount")}
		for row in rows
		if row.get("base_amount") is not None or row.get("vat_amount") is not None
	]
	return {
		"company": company,
		"currency": _currency(company),
		"period": _period(year, season),
		"lines": lines,
		"ledger_difference": flt(rows[-1].get("vat_amount")) if rows else 0,
	}


@frappe.whitelist()
@frappe.read_only()
def payroll_totals(jalali_year: int | None = None, month: int | None = None, company: str | None = None) -> dict:
	"""Social security (بیمه) and salary tax (مالیات حقوق) of a Jalali month, for the whole company.

	`month` is 1 (Farvardin) to 12 (Esfand); without it, last month. Only totals: open the reports
	IR Insurance List and IR Salary Tax List for each employee. Counts submitted salary slips.
	"""
	company = _company(company)
	year, this_month, _day = to_jalali(getdate())
	if month:
		year, month = cint(jalali_year) or year, cint(month)
	else:
		last_year, month = add_jalali_months(year, this_month, -1)
		year = cint(jalali_year) or last_year
	period = _period(year, _valid_period(str(month)))
	filters = {"company": company, "jalali_year": year, "month": str(month)}
	insurance = [row for row in _report("IR Insurance List", filters) if row.get("employee")]
	tax = [row for row in _report("IR Salary Tax List", filters) if row.get("employee")]

	def total(rows, field):
		return sum(flt(row.get(field)) for row in rows)

	return {
		"company": company,
		"currency": _currency(company),
		"period": period,
		"employees": len(insurance),
		"insurable_wage": total(insurance, "ir_insurable_wage"),
		"employee_insurance": total(insurance, "ir_employee_insurance"),
		"employer_insurance": total(insurance, "ir_employer_insurance"),
		"total_insurance": total(insurance, "total_insurance"),
		"taxable_income": total(tax, "ir_taxable_income"),
		"salary_tax": total(tax, "ir_salary_tax"),
	}


def _report(name, filters):
	"""Rows of one of the app's reports, with the desk's own checks: role, and user permissions."""
	from frappe.desk.query_report import run

	return [row for row in run(name, filters=filters, ignore_prepared_report=True)["result"] if isinstance(row, dict)]


def _company(company):
	company = company or frappe.defaults.get_user_default("Company")
	if not company:
		companies = frappe.get_list("Company", pluck="name", limit_page_length=2)
		if len(companies) != 1:
			frappe.throw(_("Company is required"))
		company = companies[0]
	if not frappe.db.exists("Company", company):
		frappe.throw(_("Company {0} not found").format(company), frappe.DoesNotExistError)
	frappe.has_permission("Company", "read", company, throw=True)
	return company


def _currency(company):
	return frappe.get_cached_value("Company", company, "default_currency")


def _valid_period(period, allowed=None):
	allowed = allowed or [*map(str, range(1, 13)), *SEASONS, "Whole Year"]
	period = str(period or "Whole Year").strip()
	if period not in allowed:
		frappe.throw(_("{0} is not a period. Use one of: {1}").format(period, ", ".join(allowed)))
	return period


def _period(year, period):
	start, end = period_range(year, period)
	name = SEASON_NAMES.get(period) or (MONTH_NAMES[int(period) - 1] if period.isdigit() else "سال")
	return {
		"label": f"{name} {year}",
		"from_date": str(start),
		"to_date": str(end),
		"jalali_from": format_jalali(start),
		"jalali_to": format_jalali(end),
	}


def _date_filter(filters, field, from_date, to_date):
	if from_date and to_date:
		filters[field] = ["between", [getdate(from_date), getdate(to_date)]]
	elif from_date:
		filters[field] = [">=", getdate(from_date)]
	elif to_date:
		filters[field] = ["<=", getdate(to_date)]


def _totals(rows, key, amount):
	totals = {}
	for row in rows:
		entry = totals.setdefault(row.get(key), {"count": 0, "amount": 0.0})
		entry["count"] += 1
		entry["amount"] += flt(row.get(amount))
	return totals


def _limit(limit):
	return min(max(cint(limit), 1), MAX_ROWS)
