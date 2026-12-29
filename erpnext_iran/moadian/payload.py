"""Build the Moadian invoice JSON (header / body / payments) from a Sales Invoice.

Field names follow the Tax Organization's invoice schema. Amounts are in Rial (company
currency) and rounded to integers. compute_invoice_lines() is shared with the print format.
"""

import json

PERSON_TYPE_CODES = {
	"Natural Person": 1,
	"Legal Entity": 2,
	"Civil Partnership": 3,
	"Foreign National": 4,
}
END_CONSUMER = 5


def _flt(value):
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


def _rial(value):
	return int(round(_flt(value)))


class InvoiceTaxError(ValueError):
	"""The recorded taxes cannot be represented safely on the official invoice."""


FIXED_CHARGE = "A fixed or per-unit charge cannot be reported as VAT; add it (freight, for example) as an invoice item"


def _is_fixed_charge(tax):
	return tax.get("charge_type") in ("Actual", "On Item Quantity")


def _differs(amount, recorded, lines):
	"""Rounding to whole rials moves a sum by up to half a rial per line; more is a real mismatch."""
	return abs(_flt(amount) - _flt(recorded)) > max(lines, 1)


def item_tax_rates(doc):
	"""ERPNext v15 stores a JSON map by item code on each tax row."""
	rates = {}
	for tax in doc.get("taxes") or []:
		detail = tax.get("item_wise_tax_detail")
		if not detail:
			return None
		if isinstance(detail, str):
			try:
				detail = json.loads(detail)
			except ValueError:
				return None
		if not isinstance(detail, dict):
			return None
		for item_code, value in detail.items():
			if isinstance(value, (list, tuple)) and not value:
				return None
			rate = value[0] if isinstance(value, (list, tuple)) else value
			rates[item_code] = rates.get(item_code, 0.0) + _flt(rate)
	return rates


def _taxes_by_item_row(doc):
	"""ERPNext v16 records company-currency amounts per item/tax row, including rounding adjustments."""
	details = doc.get("item_wise_tax_details")
	if details is None:
		return None  # v15

	items = {row.get("name") for row in doc.get("items") or []}
	taxes = {row.get("name"): row for row in doc.get("taxes") or []}
	by_item = {}
	by_tax = {}
	for detail in details:
		item, tax = detail.get("item_row"), detail.get("tax_row")
		if not item or item not in items or not tax or tax not in taxes:
			raise InvoiceTaxError("Item-wise tax detail refers to an unknown invoice row")
		amount = _flt(detail.get("amount"))
		if amount and _is_fixed_charge(taxes[tax]):
			raise InvoiceTaxError(FIXED_CHARGE)
		rate, total = by_item.get(item, (0.0, 0.0))
		by_item[item] = (rate + _flt(detail.get("rate")), total + amount)
		by_tax[tax] = by_tax.get(tax, 0.0) + amount

	# An exempt line may have no detail. A missing or incomplete taxable breakdown is unsafe.
	for name, tax in taxes.items():
		recorded = tax.get("base_tax_amount_after_discount_amount")
		if recorded is not None and _differs(by_tax.get(name), recorded, len(items)):
			raise InvoiceTaxError("Item-wise taxes do not match the invoice tax row")
	return by_item


def compute_invoice_lines(doc, default_vat_rate=0):
	by_row = _taxes_by_item_row(doc)
	rates = item_tax_rates(doc) if by_row is None else None
	if by_row is None and rates is None and doc.get("docstatus") in (1, 2):
		# Only a draft may use today's default when legacy tax details are unavailable.
		raise InvoiceTaxError("Missing or invalid item-wise tax details on the posted invoice")
	if by_row is None and any(
		_is_fixed_charge(tax) and _flt(tax.get("base_tax_amount_after_discount_amount"))
		for tax in doc.get("taxes") or []
	):
		raise InvoiceTaxError(FIXED_CHARGE)
	lines = []
	for row in doc.get("items") or []:
		qty = abs(_flt(row.get("qty")))
		after_discount = abs(_rial(row.get("base_net_amount")))
		unit_price = abs(_flt(row.get("base_price_list_rate"))) or abs(_flt(row.get("base_rate")))
		before_discount = _rial(qty * unit_price)
		if before_discount < after_discount:
			# priced above list (margin) or no list price: no discount to report
			before_discount = after_discount
			unit_price = after_discount / qty if qty else 0
		discount = before_discount - after_discount

		if by_row is not None:
			vat_rate, amount = by_row.get(row.get("name"), (0.0, 0.0))
			vat_amount = abs(_rial(amount))
		else:
			key = row.get("item_code") or row.get("item_name")
			vat_rate = rates.get(key, 0.0) if rates is not None else _flt(default_vat_rate)
			vat_amount = _rial(after_discount * vat_rate / 100)

		lines.append(
			{
				"idx": row.get("idx"),
				"item_code": row.get("item_code"),
				"description": row.get("item_name") or row.get("description"),
				"stuff_id": row.get("ir_stuff_id"),
				"uom": row.get("uom"),
				"unit_code": row.get("ir_moadian_unit_code"),
				"qty": qty,
				"unit_price": _rial(unit_price),
				"before_discount": before_discount,
				"discount": discount,
				"after_discount": after_discount,
				"vat_rate": vat_rate,
				"vat_amount": vat_amount,
				"total": after_discount + vat_amount,
			}
		)
	recorded_tax = doc.get("base_total_taxes_and_charges")
	if recorded_tax is not None and (by_row is not None or doc.get("docstatus") in (1, 2)):
		if _differs(sum(line["vat_amount"] for line in lines), abs(_flt(recorded_tax)), len(lines)):
			raise InvoiceTaxError("Line VAT does not match the invoice tax total")
	return lines


def compute_totals(lines):
	totals = {
		key: sum(line[key] for line in lines)
		for key in ("before_discount", "discount", "after_discount", "vat_amount", "total")
	}
	return totals


def build_payload(invoice, seller, buyer, lines, tax_id, timestamp_ms, invoice_type=1, reference_tax_id=None):
	"""invoice/seller/buyer are plain dicts; see moadian.api for how they are filled."""
	totals = compute_totals(lines)
	paid = min(_rial(invoice.get("paid_amount")), totals["total"])
	credit = totals["total"] - paid
	settlement = 1 if credit == 0 else (2 if paid == 0 else 3)

	header = {
		"taxid": tax_id,
		"indatim": timestamp_ms,
		"indati2m": timestamp_ms,
		"inty": int(invoice_type),
		"inno": tax_id[11:21] if tax_id else None,
		"irtaxid": reference_tax_id,
		"inp": 1,
		"ins": int(invoice.get("subject") or 1),
		"tins": seller.get("tax_code"),
		"tprdis": totals["before_discount"],
		"tdis": totals["discount"],
		"tadis": totals["after_discount"],
		"tvam": totals["vat_amount"],
		"todam": 0,
		"tbill": totals["total"],
		"setm": settlement,
		"cap": paid,
		"insp": credit,
	}
	if int(invoice_type) == 1:
		header.update(
			{
				"tob": PERSON_TYPE_CODES.get(buyer.get("person_type"), END_CONSUMER),
				"bid": buyer.get("national_id"),
				"tinb": buyer.get("economic_code") or buyer.get("national_id"),
				"bpc": buyer.get("postal_code"),
			}
		)

	body = [
		{
			"sstid": line["stuff_id"],
			"sstt": line["description"],
			"am": line["qty"],
			"mu": line["unit_code"],
			"fee": line["unit_price"],
			"prdis": line["before_discount"],
			"dis": line["discount"],
			"adis": line["after_discount"],
			"vra": line["vat_rate"],
			"vam": line["vat_amount"],
			"tsstam": line["total"],
		}
		for line in lines
	]
	return {"header": header, "body": body, "payments": []}


def validate_payload(payload):
	"""Return a list of problems that would make the Tax Organization reject the invoice."""
	problems = []
	header = payload["header"]
	if not header.get("taxid") or len(header["taxid"]) != 22:
		problems.append("Tax ID missing or not 22 characters")
	if not header.get("tins"):
		problems.append("Seller economic code / national ID missing")
	if header.get("inty") == 1 and not header.get("bid") and not header.get("tinb"):
		problems.append("Buyer national ID or economic code missing (invoice type 1)")
	if header.get("ins") in (2, 3, 4) and not header.get("irtaxid"):
		problems.append("Reference tax ID required for correction, cancellation or return")
	for i, row in enumerate(payload["body"], start=1):
		if not row.get("sstid") or len(str(row["sstid"])) != 13:
			problems.append(f"Row {i}: 13 digit goods/service ID missing")
		if not row.get("mu"):
			problems.append(f"Row {i}: Moadian unit code missing on UOM")
	return problems
