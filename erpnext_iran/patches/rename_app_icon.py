import frappe

OLD = "ERPNext Iran"


def execute():
	"""Frappe 16 names an app's desktop icon after the app's title, once: give it the new title."""
	if not frappe.db.exists("DocType", "Desktop Icon"):
		return
	if not frappe.get_meta("Desktop Icon").has_field("icon_type"):  # Frappe 15
		return
	new = frappe.get_hooks("app_title", app_name="erpnext_iran")[0]
	if frappe.db.get_value("Desktop Icon", OLD, "app") == "erpnext_iran" and not frappe.db.exists("Desktop Icon", new):
		frappe.rename_doc("Desktop Icon", OLD, new, force=True, show_alert=False)
		frappe.db.set_value("Desktop Icon", new, "label", new)
