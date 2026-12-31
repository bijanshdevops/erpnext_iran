"""Merge the Persian dictionaries of this folder (tools/fa_*.py) into erpnext_iran/translations/fa.csv.

Needs a site (onboarding English is read from its records):

    <bench>/env/bin/python <bench>/apps/erpnext_iran/tools/update_translations.py <site>

Rows the app already has for other strings are kept; rows for these sources are replaced.
"""

import csv
import io
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parent.parent
CSV_PATH = APP / "erpnext_iran" / "translations" / "fa.csv"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fa_desk import DESK  # noqa: E402
from fa_erpnext import ERPNEXT  # noqa: E402
from fa_flow import FLOW  # noqa: E402
from fa_framework import FRAMEWORK  # noqa: E402
from fa_hr import HR  # noqa: E402
from fa_labels import FORM_LABELS  # noqa: E402
from fa_missing import MISSING  # noqa: E402
from fa_overrides import CORRECTIONS, FORM_TOURS, ONBOARDING  # noqa: E402
from fa_terms import LABELS, consistent  # noqa: E402


def onboarding_sources(frappe):
	sources = {}
	for prefix, doctype, wanted in (
		("MO", "Module Onboarding", ("title", "subtitle", "success_message")),
		("OS", "Onboarding Step", ("title", "description", "action_label")),
	):
		meta = frappe.get_meta(doctype)  # Frappe 16 dropped some of these fields
		fields = [field for field in wanted if meta.has_field(field)]
		for doc in frappe.get_all(doctype, fields=["name", *fields]):
			for field in fields:
				sources[(f"{prefix}:{doc.name}", field)] = doc[field]
	return sources


def official_with_our_terms():
	"""Translations of the apps' own fa.po that name a thing with another word than ours."""
	import re

	from babel.messages.pofile import read_po

	parts = re.compile(r"\{[^{}]*\}|<[^>]*>|%\S")
	rows = {}
	for app in ("frappe", "erpnext", "hrms"):
		path = APP.parent / app / app / "locale" / "fa.po"
		if not path.exists():
			continue
		with open(path, "rb") as f:
			catalog = read_po(f)
		for message in catalog:
			english, persian = message.id, message.string
			if not (isinstance(english, str) and english and persian) or message.fuzzy:
				continue
			ours = consistent(english, persian, app)
			if ours != persian and parts.findall(ours) == parts.findall(persian):
				rows[(english, message.context) if message.context else english] = ours
	return rows


def main(site):
	import os

	import frappe

	os.chdir(APP.parent.parent / "sites")  # frappe resolves logs/ and config relative to sites/
	frappe.init(site=site, sites_path=".")
	frappe.connect()
	sources = onboarding_sources(frappe)

	# MISSING first so that hand-picked CORRECTIONS win where both define a string
	new_rows = official_with_our_terms()
	new_rows.update(MISSING)
	new_rows.update(FRAMEWORK)
	new_rows.update(ERPNEXT)
	new_rows.update(FLOW)
	new_rows.update(DESK)
	new_rows.update(HR)
	new_rows.update(FORM_LABELS)
	new_rows.update(LABELS)
	new_rows.update(CORRECTIONS)
	new_rows.update(FORM_TOURS)
	stale = []
	for key, persian in ONBOARDING.items():
		english = sources.get(key)
		if english:
			# desk JS looks the text up as-is, frappe._() strips it first: keep both keys
			new_rows[english] = persian
			new_rows[english.strip()] = persian.strip()
		else:
			stale.append(key)

	# a key is a source string, or (source, context) for context-specific translations
	def as_row(key, persian):
		return [key[0], persian, key[1]] if isinstance(key, tuple) else [key, persian]

	def row_key(row):
		return (row[0], row[2]) if len(row) > 2 and row[2] else row[0]

	# frappe._() strips its input before the lookup, desk JS does not: give padded strings
	# (e.g. "Date: ") a stripped key too
	for key, persian in list(new_rows.items()):
		if isinstance(key, str) and key != key.strip() and key.strip() not in new_rows:
			new_rows[key.strip()] = persian.strip()

	with open(CSV_PATH, encoding="utf-8", newline="") as f:
		kept = [row for row in csv.reader(f) if row and row_key(row) not in new_rows]

	out = io.StringIO()
	writer = csv.writer(out, lineterminator="\n")
	writer.writerows(kept)
	writer.writerows(sorted((as_row(k, v) for k, v in new_rows.items()), key=lambda r: (r[0], r[2:])))
	CSV_PATH.write_text(out.getvalue(), encoding="utf-8", newline="\n")

	print(f"kept {len(kept)}, wrote {len(new_rows)} (corrections, form tours and onboarding)")
	if stale:
		print("no longer on this site (skipped):", stale)


if __name__ == "__main__":
	main(sys.argv[1])
