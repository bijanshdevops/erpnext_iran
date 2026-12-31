import frappe

from erpnext_iran.utils.settings import get_settings

DEFAULT_PARTNER_LOGO = "/assets/erpnext_iran/images/greenlanco-logo.png"
DEFAULT_PARTNER_NAME = "فانوس سبز ارتباطات"
MODULE = "ERPNext Iran"


def boot_session(bootinfo):
	settings = get_settings()
	_name_sidebar(bootinfo)
	bootinfo.erpnext_iran = {
		"jalali_display": settings.get("jalali_display") or "Off",
		"persian_digits": settings.get("persian_digits") or 0,
		"persian_digits_everywhere": settings.get("persian_digits_everywhere") or 0,
		"glass_theme": settings.get("glass_theme") or 0,
		"desk_look": settings.get("desk_look") or 0,
	}


def _name_sidebar(bootinfo):
	"""Head this app's sidebar (Frappe 16) with the app's title. The module keeps its old name:
	saved records and other apps refer to it.
	"""
	sidebar = (bootinfo.get("module_sidebars") or {}).get(MODULE)
	if sidebar and sidebar.get("label") in (None, MODULE):  # else the site chose a title itself
		sidebar["label"] = frappe.get_hooks("app_title", app_name="erpnext_iran")[0]


def update_website_context(context):
	"""Partner logo for the desk loading screen (templates/includes/splash_screen.html)."""
	settings = get_settings()
	if settings.show_partner_logo:
		context["ir_partner_logo"] = settings.partner_logo or DEFAULT_PARTNER_LOGO
		context["ir_partner_name"] = DEFAULT_PARTNER_NAME if not settings.partner_logo else ""


def check_app_permission():
	"""Whether the apps screen shows this app: only to desk users who can open its first page."""
	return bool(
		frappe.get_cached_value("User", frappe.session.user, "user_type") == "System User"
		and frappe.has_permission("IR Cheque", "read")
	)
