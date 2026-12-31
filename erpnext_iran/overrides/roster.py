"""Frappe HR's shift roster (/hr): a shift dragged to another day or employee stays active.

Frappe HR moves a shift by cancelling it and making another with its status. Cancelling makes the
status Inactive first, so a shift of one day, or the first day of a longer one, comes out Inactive and
no longer counts for attendance.
"""

import frappe

from erpnext_iran.overrides.trend_periods import with_globals


@frappe.whitelist(methods=["POST"])
def swap_shift(src_shift: str, src_date: str, tgt_employee: str, tgt_date: str, tgt_shift: str | None = None):
	from hrms.api import roster

	def break_shift(assignment, date):
		status = assignment.status
		roster.break_shift(assignment, date)
		assignment.status = status

	move = with_globals(roster.swap_shift, break_shift=break_shift)
	return move(src_shift, src_date, tgt_employee, tgt_date, tgt_shift)
