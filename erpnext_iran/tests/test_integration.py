"""End-to-end tests against a real ERPNext site.

    bench --site <site> run-tests --module erpnext_iran.tests.test_integration
"""

import unittest

try:
	import frappe
	from frappe.tests.utils import FrappeTestCase
except ImportError:
	raise unittest.SkipTest("frappe is not installed") from None

from erpnext.controllers.accounts_controller import get_taxes_and_charges
from frappe import _
from frappe.utils import add_days, getdate

from erpnext_iran.moadian.api import get_moadian_payload
from erpnext_iran.setup.api import setup_company
from erpnext_iran.setup.chart_of_accounts import get_account
from erpnext_iran.utils.jalali import format_jalali

COMPANY = "شرکت آزمایشی ایران"
ABBR = "IRT"
VALID_NATIONAL_CODE = "0499370899"
VALID_IBAN = "IR820540102680020817909002"


def iran_country():
	return frappe.db.get_value("Country", {"code": "ir"}, "name")


CUSTOMER_GROUP = "IR Test Customers"
ITEM_GROUP = "IR Test Items"


def ensure_groups():
	"""A site created without the setup wizard only has the (group) root nodes."""
	if not frappe.db.exists("Customer Group", CUSTOMER_GROUP):
		frappe.get_doc(
			{"doctype": "Customer Group", "customer_group_name": CUSTOMER_GROUP,
			 "parent_customer_group": "All Customer Groups"}
		).insert()  # fmt: skip
	if not frappe.db.exists("Item Group", ITEM_GROUP):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": ITEM_GROUP, "parent_item_group": "All Item Groups"}
		).insert()


def ensure_company():
	if frappe.db.exists("Company", COMPANY):
		return frappe.get_doc("Company", COMPANY)
	company = frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": "شركت آزمايشي ايران",  # Arabic Kaf/Yeh on purpose
			"abbr": ABBR,
			"country": iran_country(),
			"default_currency": "IRR",
			"ir_economic_code": "411111111111",
			"ir_moadian_memory_id": "A1B2C3",
		}
	).insert()
	return company


class TestIranLocalization(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		settings = frappe.get_doc("Iran Localization Settings")
		settings.moadian_enabled = 1
		settings.moadian_memory_id = "A1B2C3"
		settings.save()
		ensure_groups()
		cls.company = ensure_company()
		if not get_account(COMPANY, "110101"):
			setup_company(
				COMPANY,
				apply_chart=1,
				create_taxes=1,
				vat_rate=10,
				jalali_year=1405,
				create_holiday_list=1,
			)

	def test_custom_fields_and_settings(self):
		for doctype, fieldname in [
			("Customer", "ir_national_id"),
			("Supplier", "ir_economic_code"),
			("Company", "ir_moadian_memory_id"),
			("Item", "ir_stuff_id"),
			("UOM", "ir_moadian_unit_code"),
			("Sales Invoice", "ir_tax_id"),
			("Sales Invoice Item", "ir_stuff_id"),
		]:
			self.assertTrue(frappe.get_meta(doctype).has_field(fieldname), f"{doctype}.{fieldname}")
		self.assertEqual(frappe.db.get_value("Currency", "IRR", "number_format"), "#,###")
		self.assertEqual(frappe.db.get_value("Currency", "IRR", "enabled"), 1)

	def test_warehouses_and_system_defaults(self):
		from erpnext_iran.setup.localization import apply_system_defaults, rename_default_warehouses

		rename_default_warehouses(COMPANY)
		names = set(frappe.get_all("Warehouse", filters={"company": COMPANY}, pluck="warehouse_name"))
		self.assertTrue({"همه انبارها", "انبار اصلی", "انبار محصول", "کالای در راه"} <= names, names)
		stores = frappe.db.get_value("Warehouse", {"company": COMPANY, "warehouse_name": "انبار اصلی"})
		self.assertEqual(frappe.db.get_value("Warehouse", stores, "parent_warehouse"), f"همه انبارها - {ABBR}")
		self.assertEqual(rename_default_warehouses(COMPANY), [])  # idempotent

		# record already Tehran but site defaults stale: the form would show the stale value
		frappe.db.set_single_value("System Settings", "time_zone", "Asia/Tehran")
		frappe.db.set_default("time_zone", "America/New_York")
		apply_system_defaults()
		fields = ["time_zone", "currency", "date_format", "first_day_of_the_week", "country"]
		values = frappe.db.get_values("System Settings", "System Settings", fields)[0]
		self.assertEqual(tuple(values), ("Asia/Tehran", "IRR", "yyyy-mm-dd", "Saturday", "Iran"))
		# what the System Settings form loads
		from frappe.core.doctype.system_settings.system_settings import load

		loaded = load()["defaults"]  # only Select / Data fields (time zone, date format, week start)
		for fieldname, value in zip(fields, values):
			if fieldname in loaded:
				self.assertEqual(loaded[fieldname], value, fieldname)
		self.assertEqual(loaded["time_zone"], "Asia/Tehran")
		self.assertEqual(frappe.db.get_default("country"), "Iran")

	def test_profit_and_loss_by_jalali_month(self):
		from erpnext.accounts.report.profit_and_loss_statement import profit_and_loss_statement

		from erpnext_iran.overrides import report_periods

		report_periods.apply()
		filters = frappe._dict(
			company=COMPANY,
			filter_based_on="Fiscal Year",
			period_start_date="2026-03-21",
			period_end_date="2027-03-20",
			from_fiscal_year="1405",
			to_fiscal_year="1405",
			periodicity="Monthly",
			presentation_currency="IRR",
		)
		columns, data = profit_and_loss_statement.execute(filters)[:2]
		period_columns = [c for c in columns if c["fieldname"].startswith("j1405_")]
		self.assertEqual(len(period_columns), 12)
		self.assertEqual(period_columns[0]["label"], "فروردین 1405")
		self.assertEqual(period_columns[7]["label"], "آبان 1405")

		income = next(r for r in data if r.get("account", "").startswith("4 - "))
		self.assertGreater(income["j1405_08"], 0)  # demo invoice of 3 Aban 1405 falls in Aban
		self.assertEqual(income.get("j1405_07", 0), 0)
		self.assertAlmostEqual(sum(income[c["fieldname"]] for c in period_columns), income["total"], places=2)

		# the other statements built on the same periods, plain and accumulated
		for name in ("balance_sheet", "cash_flow", "gross_and_net_profit_report"):
			report = frappe.get_module(f"erpnext.accounts.report.{name}.{name}")
			report_periods.apply()
			for accumulated in (0, 1):
				columns = report.execute(frappe._dict(filters, accumulated_values=accumulated))[0]
				self.assertEqual(len([c for c in columns if c["fieldname"].startswith("j1405_")]), 12, name)

		# switched off: ERPNext's own Gregorian months
		frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", 0)
		frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
		columns = profit_and_loss_statement.execute(filters)[0]
		self.assertFalse([c for c in columns if c["fieldname"].startswith("j1405_")])
		frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", 1)
		frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")

	def test_rial_found_by_persian_name(self):
		from frappe.desk.search import search_link

		results = search_link("Currency", "ریال", page_length=20)
		self.assertIn("IRR", [r["value"] for r in results])
		irr = next(r for r in results if r["value"] == "IRR")
		self.assertIn("ریال ایران", irr.get("description") or "")
		self.assertTrue(frappe.db.exists("Print Format", "IR Official Invoice"))

	def test_translations_win_over_other_apps(self):
		from frappe.translate import get_translations_from_apps

		from erpnext_iran.install import keep_translations_last

		keep_translations_last()
		self.assertEqual(frappe.get_installed_apps()[-1], "erpnext_iran")
		translations = get_translations_from_apps("fa")
		self.assertEqual(translations["Batch No"], "شماره بچ")  # machine translation in ERPNext
		self.assertEqual(translations["Bimonthly"], "دوماهه")  # and in Frappe HR

	def test_company_name_normalized(self):
		# created with Arabic letters; both the record ID and the name must be Persian
		self.assertEqual(self.company.name, COMPANY)
		self.assertEqual(self.company.company_name, COMPANY)
		self.assertEqual(frappe.db.get_value("Company", COMPANY, "ir_person_type"), "Legal Entity")

	def test_chart_and_defaults(self):
		accounts = frappe.get_all("Account", filters={"company": COMPANY}, pluck="account_number")
		self.assertIn("110401", accounts)
		self.assertIn("210201", accounts)
		company = frappe.get_doc("Company", COMPANY)
		self.assertEqual(company.default_receivable_account, get_account(COMPANY, "110301"))
		self.assertEqual(company.default_income_account, get_account(COMPANY, "4101"))
		self.assertEqual(company.round_off_account, get_account(COMPANY, "5213"))

	def test_tax_templates(self):
		template = frappe.get_doc("Sales Taxes and Charges Template", {"company": COMPANY})
		self.assertEqual(template.taxes[0].rate, 10)
		self.assertEqual(template.taxes[0].account_head, get_account(COMPANY, "210201"))
		self.assertTrue(frappe.db.exists("Purchase Taxes and Charges Template", {"company": COMPANY}))
		self.assertTrue(frappe.db.exists("Item Tax Template", {"company": COMPANY}))

	def test_fiscal_year_and_holidays(self):
		fy = frappe.get_doc("Fiscal Year", "1405")
		self.assertEqual(getdate(fy.year_start_date), getdate("2026-03-21"))
		self.assertEqual(getdate(fy.year_end_date), getdate("2027-03-20"))
		from erpnext_iran.setup.iran_calendar import add_iran_holidays, create_iran_holiday_list

		holiday_list = frappe.db.get_value("Company", COMPANY, "default_holiday_list")
		# a list made before the lunar holidays existed gets the missing days; running again adds none
		add_iran_holidays(holiday_list, 1405)
		self.assertEqual(add_iran_holidays(holiday_list, 1405), {"added": 0, "lunar_estimated": False})
		holidays = {
			str(h.holiday_date): h
			for h in frappe.get_all(
				"Holiday", filters={"parent": holiday_list}, fields=["holiday_date", "weekly_off", "description"]
			)
		}
		self.assertEqual(sum(1 for h in holidays.values() if not h.weekly_off), 26)  # official 1405 calendar
		self.assertEqual(holidays["2026-06-24"].description, "تاسوعای حسینی")  # 3 Tir 1405
		new_year = holidays["2026-03-21"].description  # 1 Farvardin: Nowruz and Eid al-Fitr
		self.assertIn("نوروز", new_year)
		self.assertIn("عید سعید فطر", new_year)
		self.assertEqual(holidays["2026-06-05"].weekly_off, 0)  # 15 Khordad, a Friday, counts as official

		# no official calendar for 1406 yet: estimated lunar days, marked as such
		estimated = frappe.get_all(
			"Holiday",
			filters={"parent": create_iran_holiday_list(1406), "description": ["like", "%پیش‌بینی%"]},
			pluck="holiday_date",
		)
		self.assertGreaterEqual(len(estimated), 16)

	def test_customer_validation(self):
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "علي كريمي",
				"customer_type": "Individual",
				"customer_group": CUSTOMER_GROUP,
				"ir_national_id": "0499370898",
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "0499370898", customer.insert)
		customer.ir_national_id = "۰۴۹۹۳۷۰۸۹۹"
		customer.insert()
		self.assertEqual(customer.customer_name, "علی کریمی")
		self.assertEqual(customer.ir_national_id, VALID_NATIONAL_CODE)
		self.assertEqual(customer.ir_person_type, "Natural Person")

	def test_bank_account_iban(self):
		if not frappe.db.exists("Bank", "بانک پارسیان"):
			frappe.get_doc({"doctype": "Bank", "bank_name": "بانک پارسیان"}).insert()
		account = frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": "حساب جاری",
				"bank": "بانک پارسیان",
				"iban": "IR82 0540 1026 8002 0817 9090 03",
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "IBAN", account.insert)
		account.iban = "ir82 0540 1026 8002 0817 9090 02"
		account.insert()
		self.assertEqual(account.iban, VALID_IBAN)

	def test_item_stuff_id(self):
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "IR-TEST-BAD",
				"item_name": "كالا",
				"item_group": ITEM_GROUP,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"ir_stuff_id": "123",
			}
		)
		self.assertRaisesRegex(frappe.ValidationError, "13 digits", item.insert)

	def test_sales_invoice_moadian_and_print(self):
		frappe.db.set_value("UOM", "Nos", "ir_moadian_unit_code", "1627")
		if not frappe.db.exists("Item", "IR-TEST-ITEM"):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": "IR-TEST-ITEM",
					"item_name": "کالای آزمایشی",
					"item_group": ITEM_GROUP,
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"ir_stuff_id": "2710000138624",
				}
			).insert()
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "مشتری مودیان",
				"customer_type": "Individual",
				"customer_group": CUSTOMER_GROUP,
				"ir_national_id": VALID_NATIONAL_CODE,
			}
		).insert()

		template = frappe.db.get_value("Sales Taxes and Charges Template", {"company": COMPANY}, "name")
		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": customer.name,
				"posting_date": "2026-10-25",
				"set_posting_time": 1,
				"due_date": "2026-11-25",
				"currency": "IRR",
				"conversion_rate": 1,
				"taxes_and_charges": template,
				"items": [{"item_code": "IR-TEST-ITEM", "qty": 2, "rate": 1_500_000}],
			}
		)
		si.extend("taxes", get_taxes_and_charges("Sales Taxes and Charges Template", template))
		si.insert()
		self.assertEqual(si.ir_jalali_posting_date, "1405/08/03")
		self.assertEqual(si.total_taxes_and_charges, 300_000)
		si.submit()
		si.reload()

		self.assertEqual(len(si.ir_tax_id), 22)
		self.assertTrue(si.ir_tax_id.startswith("A1B2C3"))
		self.assertEqual(si.ir_moadian_status, "Pending")

		result = get_moadian_payload(si.name)
		header = result["payload"]["header"]
		self.assertEqual(result["problems"], [], result["problems"])
		self.assertEqual((header["tadis"], header["tvam"], header["tbill"]), (3_000_000, 300_000, 3_300_000))
		self.assertEqual(header["tob"], 1)
		self.assertEqual(header["bid"], VALID_NATIONAL_CODE)
		self.assertEqual(result["payload"]["body"][0]["mu"], "1627")

		html = frappe.get_print("Sales Invoice", si.name, print_format="IR Official Invoice")
		self.assertIn("صورتحساب فروش کالا و خدمات", html)
		self.assertIn(format_jalali(si.posting_date), html)
		self.assertIn("سه میلیون و سیصد هزار ریال", html)
		self.assertIn("3,300,000", html)
		self.assertIn(si.ir_tax_id, html)

	def test_vat_return(self):
		from erpnext_iran.erpnext_iran.report.ir_vat_return import ir_vat_return

		filters = {"company": COMPANY, "jalali_year": 1405, "season": "Autumn"}

		def summary():
			rows = ir_vat_return.execute(filters)[1]
			return {r["description"]: (r["base_amount"] or 0, r["vat_amount"] or 0) for r in rows}

		before = summary()
		ensure_item("IR-VAT-ITEM", "کالای مشمول")
		exempt_template = frappe.db.get_value("Item Tax Template", {"company": COMPANY}, "name")
		ensure_item("IR-EXEMPT-ITEM", "کالای معاف", [{"item_tax_template": exempt_template}])
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "مشتری ارزش افزوده", "customer_group": CUSTOMER_GROUP,
			 "ir_economic_code": "411111111111"}
		).insert()  # fmt: skip
		if not frappe.db.exists("Supplier Group", "IR Test Suppliers"):
			frappe.get_doc(
				{"doctype": "Supplier Group", "supplier_group_name": "IR Test Suppliers",
				 "parent_supplier_group": "All Supplier Groups"}
			).insert()  # fmt: skip
		supplier = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": "تامین کننده ارزش افزوده", "supplier_group": "IR Test Suppliers"}
		).insert()

		# Aban 1405: 2,000,000 taxable + 500,000 exempt sold, 1,000,000 taxable bought
		sales_template = frappe.db.get_value("Sales Taxes and Charges Template", {"company": COMPANY}, "name")
		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": customer.name,
				"posting_date": "2026-11-01",
				"set_posting_time": 1,
				"due_date": "2026-11-30",
				"currency": "IRR",  # a fresh site's price lists are in USD
				"conversion_rate": 1,
				"taxes_and_charges": sales_template,
				"items": [
					{"item_code": "IR-VAT-ITEM", "qty": 1, "rate": 2_000_000},
					{"item_code": "IR-EXEMPT-ITEM", "qty": 1, "rate": 500_000},
				],
			}
		)  # fmt: skip
		si.extend("taxes", get_taxes_and_charges("Sales Taxes and Charges Template", sales_template))
		si.insert()
		self.assertEqual(si.total_taxes_and_charges, 200_000)
		si.submit()

		# Print and Moadian must agree with the posted VAT even when only one line is taxable.
		invoice = get_moadian_payload(si.name)["payload"]
		self.assertEqual([(row["vra"], row["vam"]) for row in invoice["body"]], [(10, 200_000), (0, 0)])
		self.assertEqual(invoice["header"]["tvam"], si.base_total_taxes_and_charges)
		self.assertEqual(invoice["header"]["tbill"], si.base_grand_total)
		html = frappe.get_print("Sales Invoice", si.name, print_format="IR Official Invoice")
		self.assertIn("2,700,000", html)
		self.assertNotIn("2,750,000", html)

		# amounts and a discount that leave fractions of a rial: still printed and reported
		odd = frappe.copy_doc(si)
		odd.items[0].rate, odd.items[1].rate = 1_234_567, 999
		odd.apply_discount_on, odd.discount_amount = "Net Total", 1001
		odd.insert()
		odd.reload()
		odd.submit()
		header = get_moadian_payload(odd.name)["payload"]["header"]
		self.assertAlmostEqual(header["tvam"], odd.base_total_taxes_and_charges, delta=2)
		self.assertTrue(frappe.get_print("Sales Invoice", odd.name, print_format="IR Official Invoice"))
		odd.reload()
		odd.cancel()  # out of the VAT return below

		purchase_template = frappe.db.get_value("Purchase Taxes and Charges Template", {"company": COMPANY}, "name")
		pi = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": COMPANY,
				"supplier": supplier.name,
				"posting_date": "2026-11-02",
				"set_posting_time": 1,
				"due_date": "2026-11-30",
				"currency": "IRR",
				"conversion_rate": 1,
				"taxes_and_charges": purchase_template,
				"items": [{"item_code": "IR-VAT-ITEM", "qty": 1, "rate": 1_000_000}],
			}
		)
		pi.extend("taxes", get_taxes_and_charges("Purchase Taxes and Charges Template", purchase_template))
		pi.insert()
		pi.submit()

		# an invoice to a customer abroad is an export sale
		abroad = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "Hamburg Trading GmbH", "customer_group": CUSTOMER_GROUP}
		).insert()
		address = frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": abroad.name,
				"address_type": "Billing",
				"address_line1": "Hafenstrasse 1",
				"city": "Hamburg",
				"country": "Germany",
				"links": [{"link_doctype": "Customer", "link_name": abroad.name}],
			}
		).insert()
		export = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": abroad.name,
				"customer_address": address.name,
				"posting_date": "2026-11-03",
				"set_posting_time": 1,
				"due_date": "2026-11-30",
				"currency": "IRR",
				"conversion_rate": 1,
				"items": [{"item_code": "IR-VAT-ITEM", "qty": 2, "rate": 2_000_000}],
			}
		).insert()
		self.assertEqual(export.ir_is_export, 1)
		export.submit()

		after = summary()

		def delta(label):
			return tuple(round(a - b, 2) for a, b in zip(after[label], before.get(label, (0, 0))))

		self.assertEqual(delta(_("Taxable Sales")), (2_000_000, 200_000))
		self.assertEqual(delta(_("Exempt Sales")), (500_000, 0))
		self.assertEqual(delta(_("Export Sales (Zero-Rated)")), (4_000_000, 0))
		self.assertEqual(delta(_("Taxable Purchases")), (1_000_000, 100_000))
		# invoices and the ledger agree
		self.assertEqual(after[_("Difference From Invoices")][1], 0)

		# by party: the customer's economic code is listed
		columns, rows = ir_vat_return.execute(dict(filters, view="Sales by Party"))[:2]
		row = next(r for r in rows if r["party"] == customer.name)
		self.assertEqual((row["taxable"], row["exempt"], row["vat"]), (2_000_000, 500_000, 200_000))
		self.assertEqual(row["ir_economic_code"], "411111111111")
		self.assertEqual(row["grand_total"], 2_700_000)
		row = next(r for r in rows if r["party"] == abroad.name)
		self.assertEqual((row["taxable"], row["exempt"], row["export"]), (0, 0, 4_000_000))

		# a season without these invoices
		spring = ir_vat_return.execute(dict(filters, season="Spring", view="Purchases by Party"))[1]
		self.assertFalse([r for r in spring if r["party"] == supplier.name])


	def test_legal_books(self):
		from erpnext_iran.books import api
		from erpnext_iran.books.data import get_journal, get_ledger

		cash, bank, sales = (get_account(COMPANY, n) for n in ("110101", "110103", "4101"))
		general_cash = frappe.db.get_value("Account", cash, "parent_account")  # 1101
		filters = frappe._dict(company=COMPANY, jalali_year=1405, period="9", level="General")  # Azar

		opening = get_ledger(filters)[0].get(general_cash, {}).get("balance", 0)
		vouchers_before = {r["voucher_number"] for r in get_journal(dict(filters, period="Whole Year"))[0]
						   if str(r["posting_date"]) < "2026-11-22"}  # fmt: skip

		def journal_entry(date, debit_account, amount, remark):
			je = frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": COMPANY,
					"posting_date": date,
					"user_remark": remark,
					"accounts": [
						{"account": debit_account, "debit_in_account_currency": amount},
						{"account": sales, "credit_in_account_currency": amount},
					],
				}
			).insert()
			je.submit()
			return je

		first = journal_entry("2026-11-25", cash, 1_000_000, "فروش نقدی")  # 4 Azar 1405
		second = journal_entry("2026-12-01", bank, 500_000, "فروش بانکی")  # 10 Azar 1405
		transfer = frappe.get_doc(
			{"doctype": "Journal Entry", "company": COMPANY, "posting_date": "2026-12-02", "accounts": [
				{"account": bank, "debit_in_account_currency": 200_000},
				{"account": cash, "credit_in_account_currency": 200_000}]}
		).insert()  # fmt: skip
		transfer.submit()

		rows = get_journal(filters)[0]
		mine = [r for r in rows if r["voucher_no"] in (first.name, second.name, transfer.name)]
		# cash to bank inside general account 1101 nets to nothing at the general level
		self.assertEqual({r["voucher_no"] for r in mine}, {first.name, second.name})
		self.assertEqual([(r["first"], r["debit"], r["credit"]) for r in mine],
						 [(True, 1_000_000, 0), (False, 0, 1_000_000), (True, 500_000, 0), (False, 0, 500_000)])  # fmt: skip
		self.assertEqual(mine[0]["jalali_date"], "1405/09/04")
		self.assertEqual(mine[0]["account_number"], "1101")
		self.assertIn("فروش نقدی", mine[0]["description"])
		# numbering continues the fiscal year's
		self.assertGreater(mine[0]["voucher_number"], max(vouchers_before, default=0))
		self.assertEqual(mine[2]["voucher_number"], mine[0]["voucher_number"] + 1)
		self.assertEqual(sum(r["debit"] for r in rows), sum(r["credit"] for r in rows))

		# subsidiary level shows the transfer
		subsidiary = get_journal(dict(filters, level="Subsidiary"))[0]
		self.assertIn(transfer.name, {r["voucher_no"] for r in subsidiary})

		ledger = get_ledger(filters)[0]
		self.assertAlmostEqual(ledger[general_cash]["balance"], opening + 1_500_000)
		bank_ledger = get_ledger(dict(filters, level="Subsidiary", account=bank))[0]
		self.assertEqual(list(bank_ledger), [bank])
		mine = [r["debit"] for r in bank_ledger[bank]["rows"] if r.get("voucher_no") in (second.name, transfer.name)]
		self.assertEqual(mine, [500_000, 200_000])

		# PDF pages carry their totals forward (rendered in Persian, as for a Persian user)
		lang, frappe.local.lang = frappe.local.lang, "fa"
		self.addCleanup(setattr, frappe.local, "lang", lang)
		api.ROWS_PER_PAGE = 2
		try:
			html = api.render_book("journal", filters)
		finally:
			api.ROWS_PER_PAGE = 30
		self.assertIn("دفتر روزنامه", html)
		self.assertIn("جمع نقل به صفحه بعد", html)
		self.assertIn("جمع نقل از صفحه قبل", html)
		html = api.render_book("ledger", filters)
		self.assertIn("دفتر کل", html)
		self.assertIn("جمع و مانده", html)
		api.download_pdf("ledger", frappe.as_json(filters))
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))

	def test_cheques(self):
		from erpnext.accounts.utils import get_balance_on

		from erpnext_iran.erpnext_iran.doctype.ir_cheque.ir_cheque import get_actions, make_movement
		from erpnext_iran.erpnext_iran.report.ir_cheque_register import ir_cheque_register

		notes_receivable, in_collection, notes_payable, bank = (
			get_account(COMPANY, n) for n in ("110302", "110303", "210102", "110103")
		)
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "مشتری چک", "customer_group": CUSTOMER_GROUP}
		).insert()
		if not frappe.db.exists("Supplier Group", "IR Test Suppliers"):
			frappe.get_doc(
				{"doctype": "Supplier Group", "supplier_group_name": "IR Test Suppliers",
				 "parent_supplier_group": "All Supplier Groups"}
			).insert()  # fmt: skip
		supplier = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": "تامین کننده چک", "supplier_group": "IR Test Suppliers"}
		).insert()

		def balances():
			return {
				"notes_receivable": get_balance_on(notes_receivable, "2027-03-20"),
				"in_collection": get_balance_on(in_collection, "2027-03-20"),
				"notes_payable": get_balance_on(notes_payable, "2027-03-20"),
				"bank": get_balance_on(bank, "2027-03-20"),
				"customer": get_balance_on(party_type="Customer", party=customer.name, company=COMPANY, date="2027-03-20"),
				"supplier": get_balance_on(party_type="Supplier", party=supplier.name, company=COMPANY, date="2027-03-20"),
			}

		def changes(before):
			after = balances()
			return {key: round(after[key] - before[key]) for key in after if round(after[key] - before[key])}

		def cheque(cheque_type, sayad_id, amount, **extra):
			doc = frappe.get_doc(
				{
					"doctype": "IR Cheque",
					"cheque_type": cheque_type,
					"company": COMPANY,
					"party_type": "Customer" if cheque_type == "Received" else "Supplier",
					"party": customer.name if cheque_type == "Received" else supplier.name,
					"sayad_id": sayad_id,
					"amount": amount,
					"issue_date": "2026-10-25",
					"due_date": "2026-12-15",
					**extra,
				}
			)
			return doc.insert()

		# received cheque: register, deposit, clear
		before = balances()
		received = cheque("Received", "۱۱۱۱۲۲۲۲۳۳۳۳۴۴۴۴", 5_000_000, serial="۱۲۳۴۵")
		self.assertEqual(received.sayad_id, "1111222233334444")
		self.assertEqual(received.notes_account, notes_receivable)
		received.submit()
		self.assertEqual(received.status, "Received")
		self.assertEqual(changes(before), {"notes_receivable": 5_000_000, "customer": -5_000_000})
		self.assertEqual(get_actions(received.name), ["deposit", "clear", "bounce", "endorse"])

		make_movement(received.name, "deposit", "2026-12-14", bank_account=bank)
		self.assertEqual(changes(before), {"in_collection": 5_000_000, "customer": -5_000_000})
		result = make_movement(received.name, "clear", "2026-12-16")
		self.assertEqual(result["status"], "Cleared")
		self.assertEqual(changes(before), {"bank": 5_000_000, "customer": -5_000_000})
		received.reload()
		self.assertEqual([m.to_status for m in received.movements], ["Received", "Deposited", "Cleared"])
		self.assertEqual(get_actions(received.name), [])
		self.assertRaises(frappe.ValidationError, make_movement, received.name, "bounce")

		# same Sayad ID twice, or a malformed one
		self.assertRaises(frappe.ValidationError, cheque, "Received", "1111222233334444", 1_000)
		self.assertRaises(frappe.ValidationError, cheque, "Received", "12345", 1_000)

		# endorsed to the supplier, then handed back bounced
		before = balances()
		endorsed = cheque("Received", "5555666677778888", 2_000_000)
		endorsed.submit()
		self.assertRaises(frappe.ValidationError, make_movement, endorsed.name, "endorse")  # no supplier
		make_movement(endorsed.name, "endorse", "2026-11-01", endorsee=supplier.name)
		self.assertEqual(changes(before), {"customer": -2_000_000, "supplier": 2_000_000})
		make_movement(endorsed.name, "bounce", "2026-12-20")
		self.assertEqual(changes(before), {})  # the customer owes again, so do we
		self.assertEqual(frappe.db.get_value("IR Cheque", endorsed.name, "status"), "Bounced")

		# issued cheque from a cheque book
		book = frappe.get_doc(
			{"doctype": "IR Cheque Book", "company": COMPANY, "bank_account": bank, "series": "۱۲/ب",
			 "first_serial": 1000, "leaves": 25}
		).insert()  # fmt: skip
		self.assertRaises(frappe.ValidationError, cheque, "Issued", "9999000011112222", 1_000,
						  cheque_book=book.name, serial="1025")  # fmt: skip
		before = balances()
		issued = cheque("Issued", "9999000011112222", 3_000_000, cheque_book=book.name, serial="1001")
		self.assertEqual((issued.bank_account, issued.notes_account), (bank, notes_payable))
		issued.submit()
		self.assertEqual(frappe.db.get_value("IR Cheque Book", book.name, "used_leaves"), 1)
		self.assertRaises(frappe.ValidationError, cheque, "Issued", "9999000011113333", 1_000,
						  cheque_book=book.name, serial="1001")  # fmt: skip
		self.assertEqual(changes(before), {"notes_payable": -3_000_000, "supplier": 3_000_000})
		make_movement(issued.name, "clear", "2026-12-15")
		self.assertEqual(changes(before), {"bank": -3_000_000, "supplier": 3_000_000})

		# the register lists open cheques by due date
		pending = cheque("Received", "1212343456567878", 700_000)
		pending.submit()
		rows = ir_cheque_register.execute({"company": COMPANY, "status": "Open"})[1]
		self.assertIn(pending.name, [r.name for r in rows])
		self.assertNotIn(received.name, [r.name for r in rows])

		# cancelling undoes every step
		before = balances()
		entries = [m.journal_entry for m in frappe.get_doc("IR Cheque", issued.name).movements]
		frappe.get_doc("IR Cheque", issued.name).cancel()
		self.assertEqual(changes(before), {"bank": 3_000_000, "supplier": -3_000_000})
		self.assertEqual({frappe.db.get_value("Journal Entry", je, "docstatus") for je in entries}, {2})
		self.assertEqual(frappe.db.get_value("IR Cheque", issued.name, "status"), "Cancelled")
		self.assertEqual(frappe.db.get_value("IR Cheque Book", book.name, "used_leaves"), 0)

	def moadian_env(self):
		"""(mock server, key path, invoice(rate) -> submitted invoice name, status(name)) with the
		settings pointing at a fresh taxpayer key; restored after the test."""
		import tempfile

		from erpnext_iran.tests.moadian_mock import MockMoadianServer

		server = MockMoadianServer("A1B2C3")
		key_path, cert_path = server.install_keys(tempfile.mkdtemp())
		settings = frappe.get_doc("Iran Localization Settings")
		saved = {f: settings.get(f) for f in ("moadian_private_key_path", "moadian_certificate_path", "moadian_auto_send")}
		settings.update({"moadian_private_key_path": key_path, "moadian_certificate_path": cert_path})
		settings.save()

		def restore():
			doc = frappe.get_doc("Iran Localization Settings")
			doc.update(saved)
			doc.save()

		self.addCleanup(restore)

		def invoice(rate):
			customer = frappe.db.get_value("Customer", {"customer_name": "مشتری مودیان"}) or frappe.get_doc(
				{"doctype": "Customer", "customer_name": "مشتری مودیان", "customer_group": CUSTOMER_GROUP,
				 "customer_type": "Individual", "ir_national_id": VALID_NATIONAL_CODE}
			).insert().name  # fmt: skip
			template = frappe.db.get_value("Sales Taxes and Charges Template", {"company": COMPANY}, "name")
			si = frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"company": COMPANY,
					"customer": customer,
					"posting_date": "2026-11-10",
					"set_posting_time": 1,
					"due_date": "2026-12-10",
					"currency": "IRR",
					"conversion_rate": 1,
					"taxes_and_charges": template,
					"items": [{"item_code": "IR-MOADIAN-ITEM", "qty": 1, "rate": rate}],
				}
			)
			si.extend("taxes", get_taxes_and_charges("Sales Taxes and Charges Template", template))
			si.insert()
			si.submit()
			return si.name

		status = lambda name: frappe.db.get_value(  # noqa: E731
			"Sales Invoice",
			name,
			["ir_moadian_status", "ir_moadian_reference", "ir_moadian_error", "ir_tax_id", "ir_invoice_subject",
			 "ir_reference_tax_id", "ir_cancel_tax_id", "ir_cancel_reference"],
			as_dict=True,
		)  # fmt: skip
		frappe.db.set_value("UOM", "Nos", "ir_moadian_unit_code", "1627")
		if not frappe.db.exists("Item", "IR-MOADIAN-ITEM"):
			frappe.get_doc(
				{"doctype": "Item", "item_code": "IR-MOADIAN-ITEM", "item_name": "کالای مودیان", "item_group": ITEM_GROUP,
				 "stock_uom": "Nos", "is_stock_item": 0, "ir_stuff_id": "2710000138624"}
			).insert()  # fmt: skip

		return server, key_path, invoice, status

	def test_moadian_sending(self):
		from unittest.mock import patch

		from erpnext_iran.moadian import sender
		from erpnext_iran.tests.moadian_mock import MockMoadianServer

		server, key_path, invoice, status = self.moadian_env()

		# accepted: sent with the tax ID, checked, accepted
		accepted = invoice(1_000_000)
		self.assertEqual(status(accepted).ir_moadian_status, "Pending")
		self.assertEqual(sender.send_invoices([accepted], session=server), {accepted: "Sent"}, status(accepted).ir_moadian_error)
		sent = status(accepted)
		self.assertTrue(sent.ir_moadian_reference)
		received = server.invoices[sent.ir_moadian_reference]["invoice"]
		self.assertEqual(received["header"]["taxid"], sent.ir_tax_id)  # decrypted and verified by the server
		self.assertEqual(sender.check_status([accepted], session=server), {accepted: "Accepted"})

		# rejected with the organization's message, then sent again once fixed
		rejected = invoice(2_000_000)
		reject = [{"code": "0200", "message": "کد کالا نامعتبر است", "errorType": "ERROR"}]
		with patch.object(MockMoadianServer, "check_invoice", staticmethod(lambda inv: reject)):
			sender.send_invoices([rejected], session=server)
		sender.check_status([rejected], session=server)
		self.assertEqual(status(rejected).ir_moadian_status, "Rejected")
		self.assertIn("کد کالا نامعتبر است", status(rejected).ir_moadian_error)
		sender.send_invoices([rejected], session=server)
		sender.check_status([rejected], session=server)
		self.assertEqual(status(rejected).ir_moadian_status, "Accepted")
		self.assertEqual(status(rejected).ir_moadian_error, "")

		# no key file: stays Pending with the reason
		missing = invoice(3_000_000)
		frappe.db.set_single_value("Iran Localization Settings", "moadian_private_key_path", "/nonexistent/key.pem")
		frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
		sender.send_invoices([missing], session=server)
		self.assertEqual(status(missing).ir_moadian_status, "Pending")
		self.assertIn("/nonexistent/key.pem", status(missing).ir_moadian_error)
		frappe.db.set_single_value("Iran Localization Settings", "moadian_private_key_path", key_path)
		frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")

		# the 5-minute job sends and checks only when automatic sending is on
		original = sender.get_client
		with patch.object(sender, "get_client", lambda company, session=None: original(company, server)):
			sender.process_queue()
			self.assertEqual(status(missing).ir_moadian_status, "Pending")
			frappe.db.set_single_value("Iran Localization Settings", "moadian_auto_send", 1)
			frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
			sender.process_queue()  # sends
			sender.process_queue()  # checks
		self.assertEqual(status(missing).ir_moadian_status, "Accepted")

	def test_moadian_incomplete_item_taxes_do_not_block_other_invoices(self):
		from erpnext_iran.moadian import sender

		server, _key, invoice, status = self.moadian_env()
		broken, valid = invoice(1_000_000), invoice(2_000_000)
		filters = {"parenttype": "Sales Invoice", "parent": broken}
		if frappe.get_meta("Sales Invoice").has_field("item_wise_tax_details"):
			frappe.db.delete("Item Wise Tax Detail", filters)
		else:
			frappe.db.set_value("Sales Taxes and Charges", filters, "item_wise_tax_detail", None)
		self.assertRaises(frappe.ValidationError, get_moadian_payload, broken)
		self.assertEqual(sender.send_invoices([broken, valid], session=server), {broken: "Pending", valid: "Sent"})
		self.assertIn("Not sent", status(broken).ir_moadian_error)
		self.assertEqual(len(server.invoices), 1)

	def test_moadian_cancel_correct_return(self):
		from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return

		from erpnext_iran.moadian import sender

		server, _key, invoice, status = self.moadian_env()

		def accept(name):
			sender.send_invoices([name], session=server)
			sender.check_status([name], session=server)
			self.assertEqual(status(name).ir_moadian_status, "Accepted")

		def received(reference):
			return server.invoices[reference]["invoice"]["header"]

		# return of an accepted invoice: subject 4, refers to the original's tax ID
		original = invoice(1_000_000)
		accept(original)
		credit_note = make_sales_return(original)
		credit_note.posting_date = "2026-11-11"  # after its invoice
		credit_note.insert()
		credit_note.submit()
		note = status(credit_note.name)
		self.assertEqual((note.ir_invoice_subject, note.ir_reference_tax_id), ("4", status(original).ir_tax_id))
		accept(credit_note.name)
		header = received(status(credit_note.name).ir_moadian_reference)
		self.assertEqual((header["ins"], header["irtaxid"]), (4, status(original).ir_tax_id))

		# a return waits until its invoice is accepted
		unsent = invoice(1_500_000)
		early = make_sales_return(unsent)
		early.posting_date = "2026-11-11"
		early.insert()
		early.submit()
		sender.send_invoices([early.name], session=server)
		self.assertEqual(status(early.name).ir_moadian_status, "Pending")
		self.assertIn(status(unsent).ir_tax_id, status(early.name).ir_moadian_error)

		# not cancellable while Moadian's answer is outstanding
		in_flight = invoice(2_000_000)
		sender.send_invoices([in_flight], session=server)
		self.assertRaises(frappe.ValidationError, frappe.get_doc("Sales Invoice", in_flight).cancel)

		# cancelling an accepted invoice sends a cancellation (subject 3) with its own tax ID
		cancelled = invoice(2_500_000)
		accept(cancelled)
		frappe.get_doc("Sales Invoice", cancelled).cancel()
		pending = status(cancelled)
		self.assertEqual(pending.ir_moadian_status, "Cancellation Pending")
		self.assertEqual(len(pending.ir_cancel_tax_id), 22)
		self.assertNotEqual(pending.ir_cancel_tax_id, pending.ir_tax_id)
		self.assertEqual(sender.send_invoices([cancelled], session=server), {cancelled: "Cancellation Sent"})
		header = received(status(cancelled).ir_cancel_reference)
		self.assertEqual((header["ins"], header["taxid"], header["irtaxid"]), (3, pending.ir_cancel_tax_id, pending.ir_tax_id))
		self.assertEqual(sender.check_status([cancelled], session=server), {cancelled: "Cancelled"})

		# cancelled then amended before the cancellation went out: a correction (subject 2) instead
		corrected = invoice(3_000_000)
		accept(corrected)
		old = frappe.get_doc("Sales Invoice", corrected)
		old.cancel()
		amendment = frappe.copy_doc(old)  # what the form's Amend button does
		amendment.docstatus = 0
		amendment.amended_from = old.name
		amendment.items[0].rate = 3_300_000
		amendment.insert()
		amendment.submit()
		new = status(amendment.name)
		self.assertEqual((new.ir_invoice_subject, new.ir_reference_tax_id), ("2", old.ir_tax_id))
		self.assertEqual(status(corrected).ir_moadian_status, "Corrected")
		accept(amendment.name)
		header = received(status(amendment.name).ir_moadian_reference)
		self.assertEqual((header["ins"], header["irtaxid"], header["tadis"]), (2, old.ir_tax_id, 3_300_000))

		# never accepted: nothing to cancel in Moadian
		never = invoice(3_500_000)
		frappe.get_doc("Sales Invoice", never).cancel()
		self.assertEqual(status(never).ir_moadian_status, "")

		# the queue gives a cancellation time to be amended before sending it
		late = invoice(4_000_000)
		accept(late)
		frappe.get_doc("Sales Invoice", late).cancel()
		frappe.db.set_single_value("Iran Localization Settings", "moadian_auto_send", 1)
		frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
		original_client = sender.get_client
		from unittest.mock import patch

		with patch.object(sender, "get_client", lambda company, session=None: original_client(company, server)):
			sender.process_queue()
			self.assertEqual(status(late).ir_moadian_status, "Cancellation Pending")
			frappe.db.set_value("Sales Invoice", late, "modified", frappe.utils.add_to_date(None, hours=-1), update_modified=False)
			sender.process_queue()  # sends
			sender.process_queue()  # checks
		self.assertEqual(status(late).ir_moadian_status, "Cancelled")

	def test_ai_functions(self):
		"""The assistant's read-only functions: figures from real documents, and the user's permissions."""
		from erpnext_iran.ai import api
		from erpnext_iran.moadian import sender

		calendar = api.jalali_calendar(jalali_year=1405, period="Autumn")
		self.assertEqual(calendar["today"]["jalali"], format_jalali(getdate()))
		self.assertEqual(
			(calendar["requested"]["label"], calendar["requested"]["from_date"], calendar["requested"]["to_date"]),
			("پاییز 1405", "2026-09-23", "2026-12-21"),
		)
		for this, last in (("this_month", "last_month"), ("this_season", "last_season"), ("this_year", "last_year")):
			day_before = add_days(getdate(calendar[this]["from_date"]), -1)
			self.assertEqual(getdate(calendar[last]["to_date"]), day_before)
		self.assertRaises(frappe.ValidationError, api.jalali_calendar, period="13")

		# Moadian: a rejected invoice is listed with the organization's message
		_server, _key, invoice, _status = self.moadian_env()
		rejected, waiting = invoice(1_000_000), invoice(2_000_000)
		sender._set(rejected, status="Rejected", error="کد اقتصادی خریدار نامعتبر است")
		answer = api.moadian_status(company=COMPANY)
		self.assertEqual([row["name"] for row in answer["invoices"]], [rejected])
		self.assertEqual(answer["invoices"][0]["messages"], "کد اقتصادی خریدار نامعتبر است")
		self.assertEqual(answer["invoices"][0]["jalali_date"], "1405/08/19")
		self.assertEqual(answer["by_status"]["Rejected"], {"count": 1, "amount": 1_100_000})
		listed = api.moadian_status(company=COMPANY, status="Pending", from_date="2026-11-10", to_date="2026-11-10")
		self.assertIn(waiting, [row["name"] for row in listed["invoices"]])

		# cheques: totals cover every cheque, also those past the limit
		customer = frappe.db.get_value("Customer", {"customer_name": "مشتری مودیان"})
		before = api.cheques_due(company=COMPANY)["by_type"].get("Received", {"count": 0, "amount": 0})
		for sayad_id, due_date in (("9999888877776661", "2026-11-05"), ("9999888877776662", "2027-01-15")):
			frappe.get_doc(
				{"doctype": "IR Cheque", "cheque_type": "Received", "company": COMPANY, "party_type": "Customer",
				 "party": customer, "sayad_id": sayad_id, "amount": 3_000_000, "issue_date": "2026-10-25",
				 "due_date": due_date}
			).insert().submit()  # fmt: skip
		answer = api.cheques_due(company=COMPANY, limit=1)
		self.assertEqual(len(answer["cheques"]), 1)
		self.assertEqual(answer["by_type"]["Received"]["amount"] - before["amount"], 6_000_000)
		answer = api.cheques_due(company=COMPANY, from_date="2027-01-15", to_date="2027-01-15", cheque_type="Received")
		self.assertEqual([(c["amount"], c["jalali_due_date"]) for c in answer["cheques"]], [(3_000_000, "1405/10/25")])

		# VAT: the report's own figures; the two invoices above are in Aban
		answer = api.vat_summary(jalali_year=1405, season="Autumn", company=COMPANY)
		lines = {line["line"]: line for line in answer["lines"]}
		self.assertGreaterEqual(lines[_("Taxable Sales")]["vat"], 300_000)
		self.assertEqual(answer["ledger_difference"], 0)

		if "hrms" in frappe.get_installed_apps():
			answer = api.payroll_totals(jalali_year=1405, month=8, company=COMPANY)
			self.assertEqual(answer["period"]["label"], "آبان 1405")
			self.assertEqual(answer["total_insurance"], answer["employee_insurance"] + answer["employer_insurance"])

		# permissions: an accounts user gets no payroll; a sales user no cheques and no VAT either
		email = "ir-ai-sales@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "فروش", "send_welcome_email": 0,
				 "roles": [{"role": "Sales User"}, {"role": "Accounts User"}]}
			).insert()  # fmt: skip
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(email)
		self.assertEqual(api.cheques_due(company=COMPANY)["currency"], "IRR")
		if "hrms" in frappe.get_installed_apps():
			self.assertRaises(frappe.PermissionError, api.payroll_totals, 1405, 8, COMPANY)
		frappe.set_user("Administrator")
		user = frappe.get_doc("User", email)
		user.set("roles", [{"role": "Sales User"}])
		user.save()
		frappe.set_user(email)
		self.assertRaises(frappe.PermissionError, api.cheques_due, company=COMPANY)
		self.assertRaises(frappe.PermissionError, api.vat_summary, 1405, "Autumn", COMPANY)

		# a user restricted to another company
		frappe.set_user("Administrator")
		other = frappe.db.get_value("Company", {"name": ["!=", COMPANY]})
		if other:
			user.set("roles", [{"role": "Accounts Manager"}])
			user.save()
			frappe.permissions.add_user_permission("Company", other, email)
			frappe.set_user(email)
			for function in (api.moadian_status, api.cheques_due, api.vat_summary):
				self.assertRaises(frappe.PermissionError, function, company=COMPANY)

	def test_flow_runs_the_ai_functions(self):
		"""Frappe 16.60+: Flow's assistant runs them as reads, and gets the app's skill and tools."""
		if frappe.__version__.startswith("15."):
			return  # no Flow there; not skipTest, which CI takes for a failure
		from frappe.flow.doctype.flow_skill.flow_skill import sync_skills
		from frappe.flow.lib.agent import sync_tools
		from frappe.flow.lib.tool import ToolContext
		from frappe.flow.tools.builtins import is_read_function

		context = ToolContext(session_id="test", agent="test", user="Administrator")
		for name, args in (
			("jalali_calendar", {}),
			("moadian_status", {"company": COMPANY}),
			("cheques_due", {"company": COMPANY}),
			("vat_summary", {"company": COMPANY}),
			("payroll_totals", {"company": COMPANY}),
		):
			if name == "payroll_totals" and "hrms" not in frappe.get_installed_apps():
				continue
			path = f"erpnext_iran.ai.api.{name}"
			self.assertTrue(is_read_function(path), name)
			# Flow runs a read in a read-only transaction, which a test's own open one rules out
			writes = frappe.db.transaction_writes
			self.assertTrue(frappe.call(path, **args), name)
			self.assertEqual(frappe.db.transaction_writes, writes, name)
		sync_tools()
		self.assertEqual(frappe.db.count("Flow Tool", {"name": ["like", "erpnext_iran/%"], "requires_confirmation": 0}), 5)
		self.assertIn("erpnext_iran/iran-accounting", sync_skills())

		from erpnext_iran.ai import tools

		self.assertIn("today", tools.jalali_calendar(ctx=context))
		self.assertNotIn("ctx", tools.cheques_due.parameters["properties"])

	def test_dashboard_chart_groups_by_jalali_month(self):
		from frappe.desk.doctype.dashboard_chart import dashboard_chart

		from erpnext_iran.overrides import chart_periods

		chart_periods.apply()
		marker = frappe.generate_hash(length=10)
		# 1 Dey, 30 Dey | 1 Bahman, 30 Bahman | 1 Esfand 1404: Gregorian months would mix them, and
		# stepping by a Gregorian month from 30 Dey (20 January) would jump over Bahman
		for date in ("2025-12-22", "2026-01-20", "2026-01-21", "2026-02-19", "2026-02-20"):
			frappe.get_doc({"doctype": "ToDo", "description": marker, "date": date}).insert()
		chart = frappe._dict(name="ir", document_type="ToDo", based_on="date", chart_type="Count")

		def config(timegrain, end="2026-03-20"):
			filters = [["ToDo", "description", "like", f"%{marker}%"]]
			result = dashboard_chart.get_chart_config(
				chart, filters, None, timegrain, frappe.utils.get_datetime("2025-12-22"), end
			)
			return result, dict(zip(result["labels"], result["datasets"][0]["values"], strict=True))

		result, months = config("Monthly")
		self.assertEqual(months, {"دی 1404": 2, "بهمن 1404": 2, "اسفند 1404": 1})
		self.assertNotIn("dates", result)
		self.assertEqual(config("Quarterly")[1], {"زمستان 1404": 5})
		self.assertEqual(config("Yearly", "2026-03-25")[1], {"1404": 5, "1405": 0})
		self.assertEqual(config("Daily", "2025-12-23")[1], {"1 دی 1404": 1, "2 دی 1404": 0})

		frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", 0)
		self.addCleanup(frappe.db.set_single_value, "Iran Localization Settings", "jalali_report_periods", 1)
		self.assertEqual(list(config("Monthly")[1].values()), [1, 2, 2, 0])  # December to March

	def jalali_periods_off(self):
		"""ERPNext's own periods, for the rest of the test."""
		frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", 0)
		self.addCleanup(frappe.db.set_single_value, "Iran Localization Settings", "jalali_report_periods", 1)

	def sales_on(self, customer, amounts):
		"""A submitted invoice for each date."""
		if not frappe.db.exists("Customer", customer):
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": customer, "customer_type": "Individual",
				 "customer_group": CUSTOMER_GROUP}
			).insert()  # fmt: skip
		if not frappe.db.exists("Item", "IR-TREND-ITEM"):
			frappe.get_doc(
				{"doctype": "Item", "item_code": "IR-TREND-ITEM", "item_name": "خدمات روند",
				 "item_group": ITEM_GROUP, "stock_uom": "Nos", "is_stock_item": 0}
			).insert()  # fmt: skip
		for date, amount in amounts.items():
			invoice = frappe.get_doc(
				{
					"doctype": "Sales Invoice",
					"company": COMPANY,
					"customer": customer,
					"set_posting_time": 1,
					"posting_date": date,
					"due_date": date,
					"items": [{"item_code": "IR-TREND-ITEM", "qty": 1, "rate": amount}],
				}
			)
			invoice.insert()
			invoice.submit()

	def test_trend_reports_by_jalali_month(self):
		from erpnext_iran.overrides import trend_periods

		trend_periods.apply()
		customer = "مشتری روند"
		# 30 Azar | 1 Dey, 30 Dey 1405: December and January would mix them
		self.sales_on(customer, {"2026-12-21": 1000, "2026-12-22": 200, "2027-01-20": 30})
		dates = {"from_date": "2026-12-01", "to_date": "2027-01-31"}

		from erpnext.accounts.report.sales_invoice_trends import sales_invoice_trends

		trends = frappe._dict(company=COMPANY, fiscal_year="1405", period="Monthly", based_on="Customer")

		def trend_row(filters):
			columns, data = sales_invoice_trends.execute(filters)[:2]
			row = next(row for row in data if row[0] == customer)
			labels = [c["label"] if isinstance(c, dict) else c.split(":")[0] for c in columns]
			return {label: value for label, value in zip(labels, row, strict=True) if value}

		amount = f"({_('Amt')})"
		row = trend_row(trends)
		self.assertEqual((row[f"آذر {amount}"], row[f"دی {amount}"]), (1000, 230))
		self.assertEqual(row[_("Total(Amt)")], 1230)
		row = trend_row(frappe._dict(trends, period="Quarterly"))
		self.assertEqual((row[f"پاییز {amount}"], row[f"زمستان {amount}"]), (1000, 230))
		self.assertIn(f"مهر - اسفند {amount}", trend_row(frappe._dict(trends, period="Half-Yearly")))

		from erpnext.selling.report.sales_analytics import sales_analytics

		filters = frappe._dict(
			tree_type="Customer", doc_type="Sales Invoice", value_quantity="Value", range="Monthly",
			company=COMPANY, **dates,
		)  # fmt: skip

		def analytics_row(**changed):
			columns, data = sales_analytics.execute(frappe._dict(filters, **changed))[:2]
			row = next(row for row in data if row["entity"] == customer)
			return {column["label"]: row.get(column["fieldname"]) for column in columns[2:]}

		total = _("Total")
		self.assertEqual(
			analytics_row(), {"آذر 1405": 1000, "دی 1405": 230, "بهمن 1405": 0, total: 1230}
		)
		self.assertEqual(
			analytics_row(range="Quarterly"), {"پاییز 1405": 1000, "زمستان 1405": 230, total: 1230}
		)
		self.assertGreater(len(analytics_row(range="Weekly")), 8)

		from erpnext.selling.report.customer_acquisition_and_loyalty import (
			customer_acquisition_and_loyalty as acquisition,
		)

		rows = acquisition.execute(frappe._dict(view_type="Monthly", company=COMPANY, **dates))[1]
		months = {(row["year"], row["month"]): row for row in rows}
		self.assertEqual(list(months), [("1405", "آذر"), ("1405", "دی"), ("1405", "بهمن")])
		self.assertGreaterEqual(months["1405", "آذر"]["new_customers"], 1)
		# two invoices in Dey, one returning customer (December and January would count two)
		self.assertGreaterEqual(months["1405", "دی"]["repeat_customers"], 1)
		self.assertGreaterEqual(months["1405", "دی"]["repeat_customer_revenue"], 230)

		self.jalali_periods_off()
		self.assertNotIn(f"آذر {amount}", trend_row(trends))
		self.assertEqual(list(analytics_row().values()), [1200, 30, 1230])
		self.assertEqual(
			len(acquisition.execute(frappe._dict(view_type="Monthly", company=COMPANY, **dates))[1]), 2
		)

	def test_stock_and_issue_analytics_by_jalali_month(self):
		from erpnext.manufacturing.report.production_analytics import production_analytics
		from erpnext.stock.report.stock_analytics import stock_analytics
		from erpnext.support.report.issue_analytics import issue_analytics

		from erpnext_iran.overrides import trend_periods

		trend_periods.apply()
		filters = frappe._dict(
			company=COMPANY, range="Monthly", from_date="2026-12-01", to_date="2027-01-31",
			value_quantity="Quantity", based_on="Customer",
		)  # fmt: skip
		for report in (stock_analytics, production_analytics, issue_analytics):
			labels = [column["label"] for column in report.execute(frappe._dict(filters))[0]]
			months = [label for label in labels if label.endswith("1405")]
			self.assertEqual(months, ["آذر 1405", "دی 1405", "بهمن 1405"], report.__name__)
		self.jalali_periods_off()
		labels = [column["label"] for column in stock_analytics.execute(frappe._dict(filters))[0]]
		self.assertFalse([label for label in labels if label.endswith("1405")])

	def test_sales_pipeline_by_jalali_month(self):
		from erpnext.crm.report.sales_pipeline_analytics import sales_pipeline_analytics

		from erpnext_iran.overrides import trend_periods

		trend_periods.apply()
		stage = frappe.get_doc({"doctype": "Sales Stage", "stage_name": frappe.generate_hash(length=8)}).insert()
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": "مشتری فرصت", "customer_type": "Individual",
			 "customer_group": CUSTOMER_GROUP}
		).insert()  # fmt: skip
		for date, amount in {"2026-12-21": 1000, "2026-12-22": 200, "2027-01-20": 30}.items():
			frappe.get_doc(
				{"doctype": "Opportunity", "opportunity_from": "Customer", "party_name": customer.name,
				 "company": COMPANY, "currency": "IRR", "conversion_rate": 1, "opportunity_amount": amount,
				 "expected_closing": date, "sales_stage": stage.name}
			).insert()  # fmt: skip

		def row(based_on, period):
			filters = frappe._dict(
				pipeline_by="Sales Stage", based_on=based_on, range=period, company=COMPANY,
				from_date="2026-12-01", to_date="2027-01-31",
			)  # fmt: skip
			columns, data, _message, chart = sales_pipeline_analytics.execute(filters)
			found = next(row for row in data if row["sales_stage"] == stage.name)
			self.assertEqual(chart["data"]["labels"], [column["label"] for column in columns[1:]])
			return {column["label"]: found.get(column["fieldname"], 0) for column in columns[1:]}

		self.assertEqual(row("Number", "Monthly"), {"آذر 1405": 1, "دی 1405": 2, "بهمن 1405": 0})
		self.assertEqual(row("Amount", "Monthly"), {"آذر 1405": 1000, "دی 1405": 230, "بهمن 1405": 0})
		self.assertEqual(row("Amount", "Quarterly"), {"پاییز 1405": 1000, "زمستان 1405": 230})
		self.jalali_periods_off()
		self.assertEqual(list(row("Amount", "Monthly").values()), [1200, 30])

	def test_customer_overview_by_jalali_month(self):
		try:
			from erpnext.buying.doctype.supplier import supplier_overview
			from erpnext.selling.doctype.customer import customer_overview
		except ImportError:
			return  # ERPNext 15 has no overview; CI takes a skipped test for a failure

		from erpnext_iran.overrides import trend_periods

		trend_periods.apply()
		customer = "مشتری نمای کلی"
		self.sales_on(customer, {"2026-12-21": 1000, "2026-12-22": 200, "2027-01-20": 30})

		def points():
			args = [getdate(date) for date in ("2026-11-22", "2027-01-20", "2027-01-20")]
			trend = customer_overview.trend(customer, COMPANY, *args, True)
			return trend, {str(point["month"]): point["value"] for point in trend["points"]}

		trend, months = points()
		self.assertEqual(months, {"2026-11-22": 1000, "2026-12-22": 230})  # 1 Azar, 1 Dey
		self.assertEqual(frappe.parse_json(frappe.as_json(trend))["points"][1]["month"], "2026-12-22")
		self.assertEqual((trend["average"], trend["has_mtd"]), (1000, True))
		trend = supplier_overview.trend("-", COMPANY, getdate("2026-11-22"), getdate("2027-01-20"), True)
		self.assertEqual([str(p["month"]) for p in trend["points"]], ["2026-11-22", "2026-12-22"])

		as_of = getdate("2027-01-20")  # 30 Dey 1405
		for module in (customer_overview, supplier_overview):
			self.assertEqual(module.resolve_period("This Quarter", COMPANY, as_of)[0], getdate("2026-12-22"))
			self.assertEqual(module.resolve_period("Last 12 Months", COMPANY, as_of)[0], getdate("2026-01-21"))
		self.jalali_periods_off()
		self.assertEqual(points()[1], {"2026-11-01": 0, "2026-12-01": 1200, "2027-01-01": 30})

	def test_budget_by_jalali_month(self):
		from erpnext.accounts.doctype.budget import budget as budgets
		from erpnext.accounts.report.budget_variance_report import budget_variance_report

		if not hasattr(budgets.Budget, "get_budget_periods"):
			return  # ERPNext 15 has no rows in a budget; CI takes a skipped test for a failure

		from erpnext_iran.overrides import budget_periods, trend_periods

		trend_periods.apply()
		budget_periods.apply()
		self.addCleanup(setattr, frappe.local, "lang", frappe.local.lang)
		cost_center = frappe.get_cached_value("Company", COMPANY, "cost_center")
		cash = get_account(COMPANY, "110101")
		account = frappe.get_doc(
			{"doctype": "Account", "account_name": "هزینهٔ آزمون بودجه", "company": COMPANY,
			 "parent_account": frappe.db.get_value(
				"Account", {"company": COMPANY, "root_type": "Expense", "is_group": 1, "parent_account": ["is", "set"]}
			 )}
		).insert().name  # fmt: skip

		def new_budget(frequency="Monthly"):
			budget = frappe.get_doc(
				{
					"doctype": "Budget",
					"company": COMPANY,
					"budget_against": "Cost Center",
					"cost_center": cost_center,
					"account": account,
					"from_fiscal_year": "1405",
					"to_fiscal_year": "1405",
					"budget_amount": 1200,
					"distribution_frequency": frequency,
					"distribute_equally": 1,
					"applicable_on_booking_actual_expenses": 1,
					"action_if_annual_budget_exceeded": "Stop",
					"action_if_accumulated_monthly_budget_exceeded": "Stop",
				}
			)
			budget.insert()
			budget.submit()
			return budget

		def spend(date, amount):
			entry = frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": COMPANY,
					"posting_date": date,
					"accounts": [
						{"account": account, "cost_center": cost_center, "debit_in_account_currency": amount},
						{"account": cash, "credit_in_account_currency": amount},
					],
				}
			)
			entry.insert()
			entry.submit()

		def refused(date, amount):
			frappe.db.savepoint("before_expense")
			with self.assertRaises(budgets.BudgetError):
				spend(date, amount)
			frappe.db.rollback(save_point="before_expense")

		def report(period="Monthly"):
			filters = frappe._dict(
				company=COMPANY, from_fiscal_year="1405", to_fiscal_year="1405", period=period,
				budget_against="Cost Center",
			)  # fmt: skip
			columns, data, _message, chart = budget_variance_report.execute(filters)
			row = next(row for row in data if row["account"] == account)
			values = [round(row[column["fieldname"]], 2) for column in columns[2:]]
			return [column["label"] for column in columns[2:]], values, chart["data"]

		budget = new_budget("Quarterly")
		rows = [(str(row.start_date), str(row.end_date), row.amount) for row in budget.budget_distribution]
		self.assertEqual(
			rows,
			[
				("2026-03-21", "2026-06-21", 300),
				("2026-06-22", "2026-09-22", 300),
				("2026-09-23", "2026-12-21", 300),
				("2026-12-22", "2027-03-20", 300),
			],
		)
		budget.cancel()
		budget = new_budget()
		self.assertEqual([row.amount for row in budget.budget_distribution], [100] * 12)

		# The limit grows on the first of Ordibehesht, 21 April (by Gregorian month, on 1 April)
		refused("2026-04-20", 150)
		spend("2026-04-21", 150)
		# The older controller leaves out what is spent after the month
		frappe.db.set_single_value("Accounts Settings", "use_legacy_budget_controller", 1)
		self.addCleanup(frappe.db.set_single_value, "Accounts Settings", "use_legacy_budget_controller", 0)
		spend("2026-04-20", 40)
		refused("2026-04-20", 70)
		frappe.db.set_single_value("Accounts Settings", "use_legacy_budget_controller", 0)

		for lang in ("en", "fa"):
			frappe.local.lang = lang
			labels, values, chart = report()
			self.assertEqual(len(labels), 39)
			self.assertIn("فروردین", labels[0])
			self.assertEqual(values[:6], [100, 40, 60, 100, 150, -50])
			self.assertEqual(values[-3:], [1200, 190, 1010])
			self.assertEqual(chart["labels"][8], "آذر 1405")
			self.assertEqual([data["values"][:3] for data in chart["datasets"]], [[100] * 3, [40, 150, 0]])
			self.assertEqual(report("Half-Yearly")[1], [600, 190, 410, 600, 0, 600, 1200, 190, 1010])
			self.assertEqual(report("Yearly")[1], [1200, 190, 1010])

		# A budget from before keeps its Gregorian rows, and the report divides them
		self.jalali_periods_off()
		budget.cancel()
		budget = new_budget("Quarterly")
		self.assertEqual(str(budget.budget_distribution[0].start_date), "2026-03-01")
		self.assertEqual(len(budget.budget_distribution), 5)
		frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", 1)
		labels, values, _chart = report()
		self.assertEqual(values[-3:], [1200, 190, 1010])
		self.assertEqual((values[1], values[4]), (40, 150))
		self.assertAlmostEqual(sum(values[0:36:3]), 1200, places=0)

	def test_employee_app_page_gets_our_files(self):
		from types import SimpleNamespace

		from werkzeug.wrappers import Response

		from erpnext_iran.overrides.employee_app import add_assets

		def page(path, html="<head><title>x</title></head>", **kwargs):
			response = Response(html, mimetype=kwargs.pop("mimetype", "text/html"), **kwargs)
			add_assets(response=response, request=SimpleNamespace(path=path, method="GET"))
			return response.get_data(as_text=True)

		for path in ("/hrms", "/hrms/dashboard/leaves"):
			html = page(path)
			self.assertIn("employee_app.bundle", html)
			self.assertLess(html.index("employee_app.bundle"), html.index("</head>"))
		self.assertNotIn("employee_app", page("/hrms-news"))
		self.assertNotIn("employee_app", page("/desk"))
		self.assertNotIn("employee_app", page("/hrms", status=404))
		self.assertNotIn("employee_app", page("/hrms", mimetype="application/json"))

		for on in (0, 1):
			frappe.db.set_single_value("Iran Localization Settings", "employee_app_look", on)
			frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
			self.assertEqual("ir-look" in page("/hrms"), bool(on))

		# the shift roster, which is also turned right to left when the user's language is Persian
		self.addCleanup(setattr, frappe.local, "lang", frappe.local.lang)
		roster = '<html lang="en"><head></head>'
		frappe.local.lang = "en"
		html = page("/hr/roster", roster)
		self.assertIn("roster.bundle", html)
		self.assertNotIn("employee_app", html)
		self.assertNotIn("rtl", html)
		self.assertNotIn("ir_texts", html)
		frappe.local.lang = "fa"
		html = page("/hr/roster", roster)
		self.assertIn('<html lang="fa" dir="rtl">', html)
		self.assertIn('"Shift for {0}": "فقط {0}"', html)

	def test_roster_words_are_translated(self):
		from erpnext_iran.overrides.employee_app import ROSTER_TEXTS

		self.assertEqual([text for text in ROSTER_TEXTS if _(text, lang="fa") == text], [])

	def test_shift_moved_in_roster_stays_active(self):
		if "hrms" not in frappe.get_installed_apps():
			return
		from erpnext_iran.overrides.roster import swap_shift

		shift = frappe.get_doc(
			{"doctype": "Shift Type", "start_time": "07:00:00", "end_time": "15:00:00"}
		).insert(set_name="شیفت آزمون")  # fmt: skip
		employees = [
			frappe.get_doc(
				{"doctype": "Employee", "first_name": name, "company": COMPANY, "gender": "Male",
				 "date_of_birth": "1990-01-01", "date_of_joining": "2023-05-01", "status": "Active"}
			).insert().name
			for name in ("آزمون یک", "آزمون دو")
		]  # fmt: skip
		assignment = frappe.get_doc(
			{"doctype": "Shift Assignment", "employee": employees[0], "company": COMPANY, "status": "Active",
			 "shift_type": shift.name, "start_date": "2026-04-04", "end_date": "2026-04-05"}
		).insert()  # fmt: skip
		assignment.submit()
		swap_shift(assignment.name, "2026-04-04", employees[1], "2026-04-06", "")
		shifts = frappe.get_all(
			"Shift Assignment",
			filters={"employee": ["in", employees], "docstatus": 1},
			fields=["employee", "start_date", "end_date", "status"],
			order_by="start_date",
			as_list=True,
		)
		self.assertEqual(
			[(employee, str(start), str(end), status) for employee, start, end, status in shifts],
			[(employees[0], "2026-04-05", "2026-04-05", "Active"), (employees[1], "2026-04-06", "2026-04-06", "Active")],
		)

	def test_amount_in_words(self):
		from erpnext_iran.overrides import amount_in_words

		amount_in_words.apply()
		old = frappe.local.lang
		try:
			frappe.local.lang = "fa"
			self.assertEqual(frappe.utils.money_in_words(297000000, "IRR"), "دویست و نود و هفت میلیون ریال")
			self.assertEqual(frappe.utils.money_in_words(0, "IRR"), "صفر ریال")
			self.assertIn("دلار", frappe.utils.money_in_words(12, "USD"))
			self.assertEqual(frappe.utils.money_in_words(-1, "IRR"), "")
			frappe.local.lang = "en"
			self.assertIn("Twelve", frappe.utils.money_in_words(12, "IRR"))
		finally:
			frappe.local.lang = old

	def test_erpnext_records_in_persian(self):
		from erpnext_iran.install import setup_translated_records

		setup_translated_records()
		self.assertTrue(frappe.get_meta("Warehouse Type").translated_doctype)
		for text, persian in {
			"A bill to a customer for what you sold.": "صورتحساب مشتری برای آنچه فروخته‌اید.",
			"Trade Receivables": "دریافتنی‌های تجاری",
			"Create Material Request": "ایجاد درخواست کالا",
		}.items():
			self.assertEqual(frappe._(text, "fa"), persian)

	def test_desk_look_switch(self):
		from erpnext_iran.boot import boot_session
		from erpnext_iran.patches.enable_desk_look import execute

		def look():
			frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")
			bootinfo = frappe._dict()
			boot_session(bootinfo)
			return bootinfo.erpnext_iran["desk_look"]

		frappe.db.set_single_value("Iran Localization Settings", "desk_look", 0)
		self.assertFalse(look())
		execute()  # a site that updates gets the new look
		self.assertTrue(look())

	def test_sign_in_page_look_and_language(self):
		from types import SimpleNamespace
		from unittest.mock import patch

		from werkzeug.wrappers import Response

		from erpnext_iran.overrides.login_page import add_look, use_site_language

		def switch(on):
			frappe.db.set_single_value("Iran Localization Settings", "login_page_look", on)
			frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")

		def page(html, path="/login"):
			response = Response(html, mimetype="text/html")
			add_look(response=response, request=SimpleNamespace(path=path, method="GET"))
			return response.get_data(as_text=True)

		def language(path, **cookies):
			frappe.local.lang = "en"
			frappe.local.request = SimpleNamespace(path=path, method="GET", cookies=cookies)
			use_site_language()
			return frappe.local.lang

		old_lang, old_request = frappe.local.lang, getattr(frappe.local, "request", None)
		form = '<head></head><body class="x"><form class="form-signin form-login"></form></body>'
		try:
			frappe.set_user("Guest")
			with patch.object(frappe, "get_system_settings", {"language": "fa"}.get):
				for on in (0, 1):
					switch(on)
					self.assertEqual("login_page.bundle" in page(form), bool(on))
					self.assertEqual(language("/login"), "fa" if on else "en")
				self.assertIn('<body class="x">\n<aside class="ir-side">', page(form))
				self.assertNotIn("ir-side", page("<head></head><body>a web page</body>"))
				self.assertEqual(language("/login", preferred_language="en"), "en")
				self.assertEqual(language("/about"), "en")
			with patch.object(frappe, "get_system_settings", {"language": "en"}.get):
				self.assertEqual(language("/login"), "en")
		finally:
			frappe.set_user("Administrator")
			frappe.local.lang = old_lang
			frappe.local.request = old_request
			if old_request is None:
				del frappe.local.request  # Frappe asks whether there is one

	def test_demo_user_cannot_lock_others_out(self):
		email, password = "ir-demo-guest@example.com", "Dz7!qkmv21Rt"
		from frappe.utils.password import check_password, update_password

		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "مهمان", "send_welcome_email": 0,
				 "roles": [{"role": "Accounts User"}]}
			).insert()  # fmt: skip
		update_password(email, password)

		def save(**values):
			user = frappe.get_doc("User", email)
			user.update(values)
			user.save()

		self.addCleanup(frappe.conf.pop, "erpnext_iran_demo_user", None)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.conf.erpnext_iran_demo_user = email
		frappe.set_user(email)
		self.assertRaises(frappe.ValidationError, save, new_password="Another9!pwXq")
		self.assertRaises(frappe.ValidationError, save, enabled=0)
		save(language="fa")  # harmless settings stay free
		check_password(email, password)

		# any other site: people change their own password
		del frappe.conf["erpnext_iran_demo_user"]
		save(new_password="Another9!pwXq")
		check_password(email, "Another9!pwXq")

	def test_payroll(self):
		if "hrms" not in frappe.get_installed_apps():
			self.skipTest("Frappe HR (hrms) is not installed")
		from erpnext_iran.erpnext_iran.report.ir_insurance_list import ir_insurance_list
		from erpnext_iran.erpnext_iran.report.ir_salary_tax_list import ir_salary_tax_list
		from erpnext_iran.payroll import dsk, lists
		from erpnext_iran.payroll.setup import setup_iran_payroll
		from erpnext_iran.utils.iran_system import encode

		structure = setup_iran_payroll(COMPANY)
		self.assertEqual(setup_iran_payroll(COMPANY), structure)  # running it again changes nothing
		employee = frappe.get_doc(
			{"doctype": "Employee", "first_name": "علی", "last_name": "رضایی", "gender": "Male",
			 "date_of_birth": "1990-01-01", "date_of_joining": "2023-05-01", "company": COMPANY,
			 "marital_status": "Married", "ir_children": 2, "ir_national_id": VALID_NATIONAL_CODE,
			 "ir_insurance_number": "0012345678", "status": "Active", "ir_father_name": "حسن",
			 "ir_id_number": "1234", "ir_id_issue_place": "تهران", "ir_ss_job_code": "123456"}
		).insert()  # fmt: skip
		assignment = frappe.get_doc(
			{"doctype": "Salary Structure Assignment", "employee": employee.name, "salary_structure": structure,
			 "company": COMPANY, "from_date": "2026-03-21", "base": 10_000_000, "currency": "IRR"}
		).insert()  # fmt: skip
		assignment.submit()

		# Aban 1405: 30 days, 10 hours of overtime
		slip = frappe.get_doc(
			{"doctype": "Salary Slip", "employee": employee.name, "posting_date": "2026-11-21",
			 "start_date": "2026-10-23", "end_date": "2026-11-21", "payroll_frequency": "Monthly",
			 "ir_overtime_hours": 10}
		).insert()  # fmt: skip
		amounts = {row.abbr: row.amount for row in slip.earnings + slip.deductions}
		self.assertEqual(slip.total_working_days, 30)
		self.assertEqual(amounts["IR_B"], 300_000_000)  # daily wage x 30
		self.assertEqual(amounts["IR_H"], 30_000_000)
		self.assertEqual(amounts["IR_F"], 22_000_000)
		self.assertEqual(amounts["IR_M"], 5_000_000)  # married
		self.assertEqual(amounts["IR_C"], 2 * 3 * 5_541_850)  # two children, 3 days of minimum wage each
		self.assertEqual(amounts["IR_S"], 3 * 5_000_000)  # three full years of service
		self.assertEqual(amounts["IR_OT"], round(10 * 10_000_000 / 7.33 * 1.4))
		gross = sum(amounts[a] for a in ("IR_B", "IR_H", "IR_F", "IR_M", "IR_C", "IR_S", "IR_OT"))
		self.assertEqual(slip.gross_pay, gross)

		insurable = gross - amounts["IR_C"]  # child allowance is not insurable
		self.assertEqual(slip.ir_insurable_wage, insurable)
		self.assertEqual(amounts["IR_SS"], round(insurable * 0.07))
		self.assertEqual(slip.ir_employer_insurance, round(insurable * 0.23))
		taxable = gross - round(amounts["IR_SS"] * 2 / 7)
		self.assertEqual(slip.ir_taxable_income, taxable)
		self.assertEqual(amounts["IR_TAX"], round((taxable - 400_000_000) * 0.10))  # first taxed step
		self.assertEqual(slip.net_pay, gross - amounts["IR_SS"] - amounts["IR_TAX"])
		slip.submit()

		filters = {"company": COMPANY, "jalali_year": 1405, "month": "8"}
		row = next(r for r in ir_insurance_list.execute(filters)[1] if r.get("name") == slip.name)
		self.assertEqual((row["payment_days"], row["daily_wage"], row["ir_insurance_number"]), (30, 10_000_000, "0012345678"))
		self.assertEqual(row["insurable_benefits"], insurable - 300_000_000)
		self.assertEqual(row["total_insurance"], amounts["IR_SS"] + slip.ir_employer_insurance)
		row = next(r for r in ir_salary_tax_list.execute(filters)[1] if r.get("name") == slip.name)
		self.assertEqual((row["ir_taxable_income"], row["ir_salary_tax"]), (taxable, amounts["IR_TAX"]))

		# the list files for the social security portal
		frappe.db.set_value("Company", COMPANY, {"ir_ss_workshop_code": "1234567890", "ir_ss_workshop_address": "تهران"})
		kar, wor = dsk.build({**filters, "list_no": "1"})
		self.assertEqual((len(kar), len(wor)), (32 + 32 * 25 + 1 + 310 + 2, 32 + 32 * 29 + 1 + 468 + 2))
		self.assertEqual(kar[29], 0x7E)
		workers = [r for r in read_dbf(wor) if r["DSW_ID1"] == "12345678"]
		self.assertEqual(len(workers), 1)
		worker = workers[0]
		self.assertEqual((worker["DSW_ID"], worker["DSW_YY"], worker["DSW_MM"], worker["DSW_LISTNO"]), ("1234567890", "5", "8", "01"))
		self.assertEqual((worker["DSW_FNAME"], worker["DSW_LNAME"], worker["DSW_SEX"]), (encode("علی"), encode("رضایی"), encode("مرد")))
		self.assertEqual((worker["DSW_BDATE"], worker["DSW_JOB"], worker["PER_NATCOD"]), ("13681011", "123456", VALID_NATIONAL_CODE))
		self.assertEqual((worker["DSW_DD"], worker["DSW_ROOZ"], worker["DSW_MAH"]), ("30", "10000000", "300000000"))
		self.assertEqual((int(worker["DSW_INC"]), int(worker["DSW_SPOUSE"])), (amounts["IR_S"], amounts["IR_M"]))
		self.assertEqual(int(worker["DSW_MASH"]), insurable)
		self.assertEqual(int(worker["DSW_MAZ"]), insurable - 300_000_000 - amounts["IR_S"] - amounts["IR_M"])
		self.assertEqual((int(worker["DSW_TOTL"]), int(worker["DSW_BIME"])), (gross, amounts["IR_SS"]))
		workshop = read_dbf(kar)[0]
		self.assertEqual(workshop["DSK_ADRS"], encode("تهران"))
		self.assertEqual(int(workshop["DSK_BIC"]) + int(workshop["DSK_TKOSO"]), sum(
			frappe.get_all("Salary Slip", filters={"name": ["in", [s.name for s in lists.get_slips(filters)]]},
						   pluck="ir_employer_insurance")))  # fmt: skip
		self.assertEqual(int(workshop["DSK_NUM"]), len(read_dbf(wor)))

		# above the insurance ceiling: 7 daily minimum wages per day
		assignment.cancel()
		frappe.get_doc(
			{"doctype": "Salary Structure Assignment", "employee": employee.name, "salary_structure": structure,
			 "company": COMPANY, "from_date": "2026-11-22", "base": 60_000_000, "currency": "IRR"}
		).insert().submit()  # fmt: skip
		high = frappe.get_doc(
			{"doctype": "Salary Slip", "employee": employee.name, "posting_date": "2026-12-21",
			 "start_date": "2026-11-22", "end_date": "2026-12-21", "payroll_frequency": "Monthly"}
		).insert()  # fmt: skip
		self.assertEqual(high.ir_insurable_wage, 7 * 5_541_850 * 30)

	def test_app_title(self):
		"""The app's new name reaches the sidebar and, on upgraded sites, the desktop icon."""
		from erpnext_iran.boot import MODULE, boot_session
		from erpnext_iran.patches.rename_app_icon import execute

		title = frappe.get_hooks("app_title", app_name="erpnext_iran")[0]
		self.assertEqual(title, "GreenLanCo ERP")
		bootinfo = frappe._dict(module_sidebars={MODULE: {"label": MODULE}, "Selling": {"label": "Selling"}})
		boot_session(bootinfo)
		self.assertEqual(bootinfo.module_sidebars[MODULE]["label"], title)
		self.assertEqual(bootinfo.module_sidebars["Selling"]["label"], "Selling")
		bootinfo = frappe._dict(module_sidebars={MODULE: {"label": "Accounts of Iran"}})
		boot_session(bootinfo)
		self.assertEqual(bootinfo.module_sidebars[MODULE]["label"], "Accounts of Iran")
		boot_session(frappe._dict())  # Frappe 15 has no sidebars

		if frappe.__version__.startswith("15."):
			execute()
			return
		frappe.db.delete("Desktop Icon", {"name": ["in", [MODULE, title]]})
		frappe.get_doc({
			"doctype": "Desktop Icon", "label": MODULE, "icon_type": "App", "link_type": "External",
			"app": "erpnext_iran", "link": "/desk/ir-cheque",
		}).insert(ignore_permissions=True)  # fmt: skip
		execute()
		execute()  # nothing left to do
		self.assertFalse(frappe.db.exists("Desktop Icon", MODULE))
		self.assertEqual(frappe.db.get_value("Desktop Icon", title, ["label", "app"]), (title, "erpnext_iran"))

	def test_partner_mark(self):
		"""The company's logo links to its website; a partner can use its own, or none."""
		from erpnext_iran.utils.partner import partner_html

		doc = frappe.get_doc("Iran Localization Settings")
		before = (doc.show_partner_logo, doc.partner_logo, doc.partner_url)

		def html(show, logo="", url=""):
			doc.update({"show_partner_logo": show, "partner_logo": logo, "partner_url": url})
			doc.flags.ignore_validate = True
			doc.save(ignore_permissions=True)
			return partner_html()

		try:
			ours = html(1)
			self.assertIn('href="https://greenlanco.ir"', ours)
			self.assertIn("greenlanco-logo.png", ours)
			self.assertEqual(html(0), "")
			theirs = html(1, "/files/logo.png", "https://example.ir/")
			self.assertIn('href="https://example.ir/"', theirs)
			self.assertNotIn("greenlanco", theirs.lower())
			self.assertNotIn("href", html(1, "/files/logo.png"))
		finally:
			html(*before)

	def test_project_costs_by_jalali_month(self):
		"""The Costing tab of a project (ERPNext 16): 29 Aban and 4 Azar are both in November."""
		from unittest.mock import patch

		try:
			from erpnext.projects.doctype.project.costing import accounts as accounts_module
			from erpnext.projects.doctype.project.costing import budgets
			from erpnext.projects.doctype.project.costing.accounts import ProjectAccounts
			from erpnext.projects.doctype.project.costing.project_costing import ProjectCosting
		except ImportError:
			return  # ERPNext 15; CI takes a skipped test for a failure
		from erpnext_iran.overrides import budget_periods, project_periods, trend_periods

		for periods in (trend_periods, budget_periods, project_periods):
			periods.apply()

		def jalali(on):
			frappe.db.set_single_value("Iran Localization Settings", "jalali_report_periods", on)
			frappe.clear_document_cache("Iran Localization Settings", "Iran Localization Settings")

		self.addCleanup(jalali, 1)
		jalali(1)
		project = frappe.get_doc(
			{"doctype": "Project", "project_name": "پروژهٔ آزمون ماه شمسی", "company": COMPANY}
		).insert()
		activity = frappe.get_doc({"doctype": "Activity Type", "activity_type": "کار آزمون ماه شمسی"}).insert().name
		parent = frappe.db.get_value(
			"Account", {"company": COMPANY, "root_type": "Expense", "is_group": 1, "parent_account": ["is", "set"]}
		)
		account = frappe.get_doc(
			{"doctype": "Account", "account_name": "هزینهٔ آزمون پروژه", "company": COMPANY, "parent_account": parent}
		).insert().name  # fmt: skip
		for date, amount in (("2026-11-20", 100), ("2026-11-25", 30), ("2026-12-21", 7)):
			frappe.get_doc({
				"doctype": "Journal Entry", "company": COMPANY, "posting_date": date,
				"accounts": [
					{"account": account, "project": project.name, "debit_in_account_currency": amount,
					 "cost_center": frappe.get_cached_value("Company", COMPANY, "cost_center")},
					{"account": get_account(COMPANY, "110101"), "credit_in_account_currency": amount},
				],
			}).insert().submit()  # fmt: skip
			frappe.get_doc({
				"doctype": "Timesheet", "company": COMPANY,
				"time_logs": [{"activity_type": activity, "project": project.name, "hours": 2,
							   "from_time": f"{date} 08:00:00", "costing_rate": amount}],
			}).insert().submit()  # fmt: skip

		def new_budget():
			return frappe.get_doc({
				"doctype": "Budget", "company": COMPANY, "budget_against": "Project", "project": project.name,
				"account": account, "from_fiscal_year": "1405", "to_fiscal_year": "1405", "budget_amount": 1200,
				"distribution_frequency": "Monthly", "distribute_equally": 1,
			}).insert().submit()  # fmt: skip

		def ledger():
			accounts = ProjectAccounts(project.name).build()
			self.assertEqual([(row["actual"], row["entries"]) for row in accounts["rows"]], [(137, 3)])
			return {row["month"]: (row["actual"], round(row["budget"], 2)) for row in accounts["monthly"]}

		def to_date():
			budget = ProjectAccounts(project.name).budgets[account]
			return round(budgets.monthly_budget_to_date(budget), 2)

		def on_15_dey(value=None, *args):
			return getdate(value or "2027-01-05", *args)

		for module in (accounts_module, budgets, budget_periods):
			patcher = patch.object(module, "getdate", on_15_dey)
			patcher.start()
			self.addCleanup(patcher.stop)

		budget = new_budget()
		months = ledger()
		self.assertEqual([*months][0], "1405-01")
		self.assertEqual([*months.items()][-3:], [("1405-08", (100, 800)), ("1405-09", (137, 900)), ("1405-10", (137, 1000))])
		self.assertEqual(to_date(), 1000)
		labour = {row["month"]: row["labour"] for row in ProjectCosting(project.name).monthly()}
		self.assertEqual(labour, {"1405-08": 200, "1405-09": 74})

		jalali(0)
		labour = {row["month"]: row["labour"] for row in ProjectCosting(project.name).monthly()}
		self.assertEqual(labour, {"2026-11": 260, "2026-12": 14})
		budget.cancel()
		new_budget()  # over Gregorian months
		gregorian = to_date()
		self.assertEqual(ledger()["2026-11"][0], 130)
		jalali(1)
		self.assertEqual(to_date(), gregorian)  # as ERPNext checks this budget
		self.assertEqual(ledger()["1405-08"][0], 100)
		accounts = ProjectAccounts(project.name)
		self.assertAlmostEqual(sum(accounts.budgets[account]["by_month"].values()), 1200, 2)


def read_dbf(data):
	"""Records of a dBASE III file as {field: stripped text} (Persian fields stay Iran System bytes)."""
	count, header, _length = int.from_bytes(data[4:8], "little"), int.from_bytes(data[8:10], "little"), int.from_bytes(data[10:12], "little")
	fields, pos = [], 32
	while data[pos] != 0x0D:
		fields.append((data[pos : pos + 11].split(b"\0")[0].decode(), data[pos + 16]))
		pos += 32
	records, pos = [], header
	for _ in range(count):
		pos += 1  # deletion flag
		record = {}
		for name, size in fields:
			raw = data[pos : pos + size].strip(b" ")
			record[name] = raw.decode() if raw.isascii() else raw
			pos += size
		records.append(record)
	return records


def ensure_item(item_code, item_name, taxes=None):
	if not frappe.db.exists("Item", item_code):
		frappe.get_doc(
			{"doctype": "Item", "item_code": item_code, "item_name": item_name, "item_group": ITEM_GROUP,
			 "stock_uom": "Nos", "is_stock_item": 0, "taxes": taxes or []}
		).insert()  # fmt: skip
