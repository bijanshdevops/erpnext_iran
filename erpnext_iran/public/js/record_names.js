// Units, modes of payment, territories and other records that come with ERPNext in English: forms show
// them in the user's language (Translated Doctype), but their own lists do not. Lists do too now.
(function () {
	const List = frappe.views && frappe.views.ListView;
	if (!List || !List.prototype.get_subject_text) return;
	const original = List.prototype.get_subject_text;
	List.prototype.get_subject_text = function (doc) {
		const text = original.apply(this, arguments);
		const translated = (frappe.boot.translated_doctypes || []).concat("Party Type");
		return translated.includes(this.doctype) && text === doc.name ? __(text) : text;
	};
})();
