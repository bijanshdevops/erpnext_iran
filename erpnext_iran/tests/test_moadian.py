import datetime
import json
import unittest

from erpnext_iran.moadian import payload, taxid


class TestTaxId(unittest.TestCase):
	def test_verhoeff(self):
		self.assertEqual(taxid.verhoeff_check_digit("236"), 3)
		self.assertTrue(taxid.verhoeff_is_valid("2363"))
		self.assertFalse(taxid.verhoeff_is_valid("2364"))

	def test_structure(self):
		ts = datetime.datetime(2025, 3, 21, 10, 0, tzinfo=datetime.timezone.utc).timestamp()
		tax_id = taxid.generate_tax_id("a1b2c3", ts, 1234)
		self.assertEqual(len(tax_id), 22)
		self.assertTrue(tax_id.startswith("A1B2C3"))
		days = int(ts // 86400)
		self.assertEqual(int(tax_id[6:11], 16), days)
		self.assertEqual(taxid.serial_from_tax_id(tax_id), 1234)

		numeric_memory = "".join(c if c.isdigit() else str(ord(c)) for c in "A1B2C3")
		decimal = numeric_memory.zfill(6) + str(days).zfill(6) + str(1234).zfill(12)
		self.assertTrue(taxid.verhoeff_is_valid(decimal + tax_id[-1]))

	def test_rejects(self):
		with self.assertRaises(ValueError):
			taxid.generate_tax_id("ABC", 0, 1)
		with self.assertRaises(ValueError):
			taxid.generate_tax_id("ABCDEF", 0, 0)


def make_invoice(taxes=True, detail_as_json=True):
	items = [
		{"idx": 1, "item_code": "A", "item_name": "کالای الف", "ir_stuff_id": "2710000138624",
		 "uom": "Nos", "qty": 2, "base_price_list_rate": 1_000_000, "base_rate": 900_000,
		 "base_net_amount": 1_800_000},
		{"idx": 2, "item_code": "B", "item_name": "خدمت ب", "ir_stuff_id": "2720000114542",
		 "uom": "Hour", "qty": 3, "base_price_list_rate": 0, "base_rate": 500_000,
		 "base_net_amount": 1_500_000},
	]  # fmt: skip
	detail = {"A": [10, 180_000], "B": [0, 0]}
	tax_rows = [{"item_wise_tax_detail": json.dumps(detail) if detail_as_json else detail}]
	return {"items": items, "taxes": tax_rows if taxes else []}


class TestPayload(unittest.TestCase):
	def test_lines(self):
		lines = payload.compute_invoice_lines(make_invoice(), default_vat_rate=10)
		a, b = lines
		self.assertEqual(
			(a["unit_price"], a["before_discount"], a["discount"], a["after_discount"]),
			(1_000_000, 2_000_000, 200_000, 1_800_000),
		)
		self.assertEqual((a["vat_rate"], a["vat_amount"], a["total"]), (10, 180_000, 1_980_000))
		self.assertEqual((b["unit_price"], b["discount"], b["vat_amount"], b["total"]), (500_000, 0, 0, 1_500_000))

	def test_vat_fallbacks(self):
		no_tax = payload.compute_invoice_lines(make_invoice(taxes=False), 10)
		self.assertEqual([line["vat_rate"] for line in no_tax], [0, 0])
		dict_detail = payload.compute_invoice_lines(make_invoice(detail_as_json=False), 10)
		self.assertEqual([line["vat_rate"] for line in dict_detail], [10, 0])
		unparsed = make_invoice()
		unparsed["taxes"][0]["item_wise_tax_detail"] = "not json"
		self.assertEqual([line["vat_rate"] for line in payload.compute_invoice_lines(unparsed, 10)], [10, 10])

	def test_v15_posted_invoice_never_uses_current_default(self):
		inv = make_invoice()
		inv.update(docstatus=1, base_total_taxes_and_charges=180_000)
		lines = payload.compute_invoice_lines(inv, 12)
		self.assertEqual([(line["vat_rate"], line["vat_amount"]) for line in lines], [(10, 180_000), (0, 0)])
		for bad_detail in (None, "not json", {"A": []}):
			inv["taxes"][0]["item_wise_tax_detail"] = bad_detail
			with self.assertRaises(payload.InvoiceTaxError):
				payload.compute_invoice_lines(inv, 12)

	def test_v16_uses_recorded_amounts_by_row_even_with_duplicate_item_codes(self):
		inv = make_invoice()
		first, second = inv["items"]
		first["name"], second["name"] = "item-1", "item-2"
		second["item_code"] = first["item_code"]
		inv["taxes"] = [{"name": "vat", "base_tax_amount_after_discount_amount": 180_001}]
		inv["item_wise_tax_details"] = [
			{"item_row": "item-2", "tax_row": "vat", "rate": 0, "amount": 0},
			{"item_row": "item-1", "tax_row": "vat", "rate": 10, "amount": 180_001},
		]
		for default in (10, 12):
			lines = payload.compute_invoice_lines(inv, default)
			self.assertEqual([(line["vat_rate"], line["vat_amount"]) for line in lines], [(10, 180_001), (0, 0)])
			self.assertEqual(payload.compute_totals(lines)["total"], 3_480_001)

	def test_v16_return_and_non_applicable_item(self):
		inv = make_invoice()
		for index, item in enumerate(inv["items"]):
			item.update(name=f"row-{index}", qty=-item["qty"], base_net_amount=-item["base_net_amount"])
		inv["taxes"] = [{"name": "vat", "base_tax_amount_after_discount_amount": -162_000}]
		inv["item_wise_tax_details"] = [
			{"item_row": "row-0", "tax_row": "vat", "rate": 9, "amount": -162_000},
		]
		lines = payload.compute_invoice_lines(inv, 10)
		self.assertEqual([(line["vat_rate"], line["vat_amount"]) for line in lines], [(9, 162_000), (0, 0)])

	def test_v16_empty_exempt_breakdown_does_not_use_the_default(self):
		inv = make_invoice()
		inv["taxes"] = [{"name": "vat", "base_tax_amount_after_discount_amount": 0}]
		inv["item_wise_tax_details"] = []
		self.assertEqual(payload.compute_totals(payload.compute_invoice_lines(inv, 10))["vat_amount"], 0)

	def test_v16_checks_each_tax_row_and_the_invoice_total(self):
		inv = make_invoice()
		inv["items"][0]["name"] = "line"
		inv["taxes"] = [
			{"name": "tax", "base_tax_amount_after_discount_amount": 126_000},
			{"name": "levy", "base_tax_amount_after_discount_amount": 54_000},
		]
		inv["item_wise_tax_details"] = [
			{"item_row": "line", "tax_row": "tax", "rate": 7, "amount": 126_000},
			{"item_row": "line", "tax_row": "levy", "rate": 3, "amount": 54_000},
		]
		inv["base_total_taxes_and_charges"] = 180_000
		first = payload.compute_invoice_lines(inv, 12)[0]
		self.assertEqual((first["vat_rate"], first["vat_amount"]), (10, 180_000))
		inv["base_total_taxes_and_charges"] += 3  # more than rounding two lines can explain
		with self.assertRaisesRegex(payload.InvoiceTaxError, "invoice tax total"):
			payload.compute_invoice_lines(inv, 12)
		inv["item_wise_tax_details"].pop()
		with self.assertRaisesRegex(payload.InvoiceTaxError, "invoice tax row"):
			payload.compute_invoice_lines(inv, 12)

	def test_rounding_to_whole_rials_is_not_a_mismatch(self):
		# 10% of 15 is 1.5: three lines round to 6 rials, the invoice's own total is 4 or 5
		items = [
			{"idx": i, "name": f"r{i}", "item_code": f"I{i}", "qty": 1, "base_net_amount": 15, "base_rate": 15}
			for i in range(3)
		]
		v15 = {
			"docstatus": 1,
			"items": items,
			"taxes": [{"name": "vat", "item_wise_tax_detail": json.dumps({f"I{i}": [10, 1.5] for i in range(3)})}],
			"base_total_taxes_and_charges": 4,
		}
		v16 = {
			"docstatus": 1,
			"items": items,
			"taxes": [{"name": "vat", "base_tax_amount_after_discount_amount": 4.5}],
			"item_wise_tax_details": [
				{"item_row": f"r{i}", "tax_row": "vat", "rate": 10, "amount": 1.5} for i in range(3)
			],
			"base_total_taxes_and_charges": 4.5,
		}
		for inv in (v15, v16):
			self.assertEqual([line["vat_amount"] for line in payload.compute_invoice_lines(inv)], [2, 2, 2])

	def test_v15_rejects_fixed_charges(self):
		inv = make_invoice()
		inv["taxes"].append(
			{"charge_type": "Actual", "base_tax_amount_after_discount_amount": 50_000, "item_wise_tax_detail": "{}"}
		)
		with self.assertRaisesRegex(payload.InvoiceTaxError, "invoice item"):
			payload.compute_invoice_lines(inv)

	def test_v16_rejects_unlinked_details_and_fixed_charges(self):
		inv = make_invoice()
		inv["taxes"] = [{"name": "freight", "charge_type": "Actual"}]
		inv["item_wise_tax_details"] = [{"item_row": "line", "tax_row": "freight", "amount": 50_000}]
		with self.assertRaisesRegex(payload.InvoiceTaxError, "unknown invoice row"):
			payload.compute_invoice_lines(inv)
		inv["items"][0]["name"] = "line"
		with self.assertRaisesRegex(payload.InvoiceTaxError, "per-unit charge"):
			payload.compute_invoice_lines(inv)

	def test_return_invoice_amounts_are_positive(self):
		inv = make_invoice()
		for row in inv["items"]:
			row["qty"] = -row["qty"]
			row["base_net_amount"] = -row["base_net_amount"]
		lines = payload.compute_invoice_lines(inv, 10)
		self.assertEqual(lines[0]["after_discount"], 1_800_000)
		self.assertEqual(lines[0]["qty"], 2)

	def test_build_and_validate(self):
		lines = payload.compute_invoice_lines(make_invoice(), 10)
		for line in lines:
			line["unit_code"] = "1627"
		tax_id = taxid.generate_tax_id("A1B2C3", 1_742_550_000, 7)
		data = payload.build_payload(
			{"subject": 1, "paid_amount": 1_000_000},
			{"tax_code": "14000000000001"},
			{"person_type": "Legal Entity", "national_id": "10100123459", "postal_code": "1193653471"},
			lines,
			tax_id,
			1_742_550_000_000,
		)
		h = data["header"]
		self.assertEqual((h["tprdis"], h["tdis"], h["tadis"], h["tvam"], h["tbill"]),
			(3_500_000, 200_000, 3_300_000, 180_000, 3_480_000))  # fmt: skip
		self.assertEqual((h["setm"], h["cap"], h["insp"]), (3, 1_000_000, 2_480_000))
		self.assertEqual((h["tob"], h["tinb"], h["inno"]), (2, "10100123459", tax_id[11:21]))
		self.assertEqual(len(data["body"]), 2)
		self.assertEqual(payload.validate_payload(data), [])

		without_buyer = payload.build_payload({}, {"tax_code": "1"}, {}, lines, tax_id, 0, invoice_type=2)
		self.assertNotIn("tob", without_buyer["header"])
		self.assertEqual(without_buyer["header"]["setm"], 2)

	def test_validate_reports_problems(self):
		lines = payload.compute_invoice_lines(make_invoice(), 10)
		lines[0]["stuff_id"] = None
		data = payload.build_payload({"subject": 4}, {}, {}, lines, None, 0)
		problems = payload.validate_payload(data)
		self.assertEqual(len(problems), 7, problems)
