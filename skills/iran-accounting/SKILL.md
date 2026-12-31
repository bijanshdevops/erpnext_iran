---
name: iran-accounting
description: Iranian accounting on this site. Use for questions about سامانه مودیان (Moadian e-invoices), چک (cheques), ارزش افزوده (VAT), بیمه و مالیات حقوق (payroll insurance and tax), or any date or period given in the Persian calendar, such as ماه گذشته, فصل پاییز or مهر ۱۴۰۵.
---

This site keeps Iranian accounts with the GreenLanCo ERP app. Five read-only functions answer the
common questions. Call them with `call_api`; they run without approval and follow the user's
permissions. Every argument is optional.

| Question | method | args |
|---|---|---|
| Persian dates and periods | `erpnext_iran.ai.api.jalali_calendar` | `jalali_year`, `period` |
| Moadian: rejected, waiting or accepted invoices | `erpnext_iran.ai.api.moadian_status` | `company`, `status`, `from_date`, `to_date`, `limit` |
| Cheques due, overdue or bounced, and their totals | `erpnext_iran.ai.api.cheques_due` | `company`, `from_date`, `to_date`, `cheque_type`, `status`, `limit` |
| VAT of a season | `erpnext_iran.ai.api.vat_summary` | `jalali_year`, `season`, `company` |
| Social security and salary tax of a month | `erpnext_iran.ai.api.payroll_totals` | `jalali_year`, `month`, `company` |

## Dates

- Records and all `from_date` / `to_date` arguments are Gregorian (YYYY-MM-DD). People here speak in
  Persian dates. Never convert a date in your head: call `jalali_calendar`.
- It gives today and this/last month, season and year. For another period pass `jalali_year` and
  `period`: "1" (فروردین) to "12" (اسفند), "Spring", "Summer", "Autumn", "Winter" or "Whole Year".
- "چک‌های ده روز آینده": take today's date from `jalali_calendar`, then call `cheques_due` with
  `from_date` today and `to_date` ten days later. Without `from_date` overdue cheques are included.
- The fiscal year starts on 1 Farvardin. The VAT seasons are Spring (1-3) to Winter (10-12).

## Answers

- Answer in the user's language. In Persian, show Persian dates and amounts with thousands
  separators and the currency; IRR is ریال. Do not turn rials into tomans unless asked.
- Use the totals the functions return instead of adding up the listed rows: a list may be cut at
  `limit`, and `total` says how many there are.
- Moadian: explain a rejected invoice from its `messages`. Its status changes only when the app
  sends it again after a correction; do not edit the Moadian fields of an invoice.
- VAT and payroll figures come from the reports IR VAT Return, IR Insurance List and IR Salary Tax
  List. They help prepare a declaration and do not replace it: say so when the user is about to file
  one, and mention a `ledger_difference` that is not 0.
- If a function says the user has no permission, say which one, and do not look for a way around it.

Other reports of the app: IR Cheque Register, IR Journal Book and IR General Ledger Book, which
`run_report` runs.
