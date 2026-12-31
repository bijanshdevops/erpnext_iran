"""The mark of the company behind the site, with a link to its website.

GreenLanCo's by default. A partner can set its own logo and website in Iran Localization Settings, or
switch the mark off. The page styles are in public/scss/partner.scss.
"""

import frappe
from frappe import _
from frappe.utils import escape_html, validate_url

from erpnext_iran.utils.settings import get_settings

LOGO = "/assets/erpnext_iran/images/greenlanco-logo.png"
WEBSITE = "https://greenlanco.ir"


def get_partner():
	"""{logo, name, url} or None. `name` is empty for a partner's own logo, which says it itself."""
	settings = get_settings()
	if not settings.show_partner_logo:
		return None
	if settings.partner_logo:
		url = (settings.partner_url or "").strip()
		if not validate_url(url, valid_schemes=("http", "https")):
			url = ""
		return frappe._dict(logo=settings.partner_logo, name="", url=url)
	name = "GreenLanCo فانوس سبز ارتباطات" if frappe.local.lang == "fa" else "GreenLanCo"
	return frappe._dict(logo=LOGO, name=name, url=WEBSITE)


def partner_html():
	partner = get_partner()
	if not partner:
		return ""
	site = partner.url.split("://")[-1].strip("/")
	text = f"<b>{escape_html(partner.name)}</b>" if partner.name else ""
	if site:
		where = f'<bdi dir="ltr">{escape_html(site)}</bdi>'
		text += f"<span>{escape_html(_('Setup and support at {0}')).format(where)}</span>"
	inside = f'<img src="{escape_html(partner.logo)}" alt="" width="44" height="44"><span class="ir-partner-text">{text}</span>'
	if partner.url:
		inside = f'<a href="{escape_html(partner.url)}" target="_blank" rel="noopener">{inside}</a>'
	return f'<footer class="ir-partner">{inside}</footer>'
