"""The Persian dictionaries (tools/): one word for each thing, and every placeholder kept."""

import csv
import importlib.util
import pathlib
import re
import unittest

APP = pathlib.Path(__file__).resolve().parents[2]


@unittest.skipUnless((APP / "tools" / "fa_terms.py").exists(), "tools/ is not installed")
class TestTerms(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		spec = importlib.util.spec_from_file_location("fa_terms", APP / "tools" / "fa_terms.py")
		cls.terms = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(cls.terms)

	def test_consistent(self):
		for english, persian, ours in (
			("Item Code", "کد آیتم", "کد کالا"),
			("Items", "آیتم‌ها", "کالاها"),
			("New Item", "آیتم جدید", "کالای جدید"),
			("Remove this item from the list", "این آیتم را حذف کنید", "این کالا را حذف کنید"),
			("Delivery Notes", "یادداشت‌های تحویل", "حواله‌های خروج"),
			("Create Material Request", "ایجاد درخواست مواد", "ایجاد درخواست کالا"),
			("Submit the document", "سند را ارسال کنید", "سند را ثبت کنید"),
			("Send email on submit", "ارسال ایمیل هنگام ثبت", "ارسال ایمیل هنگام ثبت"),
			("Default BOM", "BOM پیش‌فرض", "فهرست مواد پیش‌فرض"),
		):
			self.assertEqual(self.terms.consistent(english, persian), ours)
		self.assertEqual(self.terms.consistent("Add item to sidebar", "افزودن آیتم", "frappe"), "افزودن آیتم")

	def test_placeholders(self):
		with open(APP / "erpnext_iran" / "translations" / "fa.csv", encoding="utf-8") as f:
			for row in csv.reader(f):
				wanted, found = (set(re.findall(r"\{\d*\}", text)) for text in row[:2])
				self.assertLessEqual(found, wanted, row)
