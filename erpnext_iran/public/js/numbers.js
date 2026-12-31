// Shortened numbers in Persian, on number cards and chart axes: «۲٫۱۲ میلیارد ریال» in place of
// "2 ﷼ B". Frappe has the units of a few countries, not these; and it puts the unit after the
// currency, and drops the decimals of a currency that has none (2.12 and 1.6 both read as 2).
(function () {
	if (!frappe.boot || frappe.boot.lang !== "fa") return;

	// a no-break space inside a unit: Frappe splits the number from its unit at the space
	const UNITS = [
		{ divisor: 1.0e12, symbol: "هزار\u00a0میلیارد" },
		{ divisor: 1.0e9, symbol: "میلیارد" },
		{ divisor: 1.0e6, symbol: "میلیون" },
		{ divisor: 1.0e3, symbol: "هزار" },
	];
	frappe.utils.get_number_system = () => UNITS;

	const currencyName = (currency) => {
		const symbol = get_currency_symbol(currency);
		return ["﷼", "IRR"].includes(symbol) ? "ریال" : symbol || "";
	};
	const plain = (number) => String(parseFloat(Number(number).toFixed(2)));

	const Card = frappe.widget && frappe.widget.widget_factory && frappe.widget.widget_factory.number_card;
	if (Card) {
		const original = Card.prototype.set_formatted_number;
		Card.prototype.set_formatted_number = function (df, doc) {
			original.apply(this, arguments);
			if (this.number === null || isNaN(this.number) || this.card_doc.show_full_number) return;
			const currency =
				this.card_doc.currency ||
				(df && df.fieldtype === "Currency" && frappe.meta.get_field_currency(df, doc));
			if (!currency) return;
			const [number, unit] = frappe.utils.shorten_number(this.number, null, 5).split(" ");
			this.formatted_number = [unit ? plain(number) : format_number(number, "#,###", 0), unit, currencyName(currency)]
				.filter(Boolean)
				.join(" ");
		};
	}

	// A chart's axis: Frappe shortens the number, then formats what is left as currency and adds the
	// unit. The axis keeps the number and its unit; the values themselves name the currency.
	let shortened = null;
	const axisNumber = frappe.utils.format_chart_axis_number;
	const formatCurrency = window.format_currency;
	if (axisNumber && formatCurrency) {
		frappe.utils.format_chart_axis_number = function () {
			const text = axisNumber.apply(this, arguments);
			shortened = parseFloat(text);
			Promise.resolve().then(() => (shortened = null)); // it is for the very next call only
			return text;
		};
		window.format_currency = function (value) {
			const isAxis = shortened !== null && value === shortened && arguments.length === 3;
			shortened = null;
			return isAxis ? plain(value) : formatCurrency.apply(this, arguments);
		};
	}

	// The overview of a customer or supplier (ERPNext 16.60) writes amounts and dates by itself, and
	// its code comes with the form.
	$(document).on("form-load", () => {
		const Overview = window.erpnext && erpnext.PartyOverview;
		if (!Overview || Overview.prototype.ir_patched) return;
		Overview.prototype.ir_patched = true;
		Overview.prototype.short_money = function (value) {
			const [number, unit] = frappe.utils.shorten_number(Math.abs(flt(value)), null, 4).split(" ");
			const amount = [plain(number || 0), unit, currencyName(this.currency)].filter(Boolean).join(" ");
			return flt(value) < 0 ? `-${amount}` : amount;
		};
		const J = erpnext_iran.jalali;
		const periodText = Overview.prototype.period_text;
		Overview.prototype.period_text = function () {
			const range = this.overview && this.overview.data && this.overview.data.period_range;
			const mode = ((frappe.boot.erpnext_iran || {}).jalali_display) || "Off";
			if (!range || mode === "Off") return periodText.apply(this, arguments);
			const [from, to] = [range.from_date, range.to_date].map((date) => J.fromISO(date));
			const day = (j) => `${j.jd} ${J.MONTH_NAMES[j.jm - 1]}`;
			return `${day(from)}${from.jy === to.jy ? "" : ` ${from.jy}`} تا ${day(to)} ${to.jy}`;
		};
	});

	// The charts of version 16 are drawn in a shadow root with their own font, which has no Persian
	// letters or digits.
	const attachShadow = Element.prototype.attachShadow;
	Element.prototype.attachShadow = function () {
		const root = attachShadow.apply(this, arguments);
		if (this.classList.contains("frappe-island")) {
			const style = document.createElement("style");
			style.textContent = "*, text { font-family: var(--font-stack) !important; } .truncate { line-height: 1.7; }";
			root.appendChild(style);
		}
		return root;
	};
})();
