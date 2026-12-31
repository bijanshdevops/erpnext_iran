// The Overview and Costing tabs of a project (ERPNext 16) in Jalali. Both are ES modules of ERPNext
// with no way in, so this works on what they ask of the page: moment, Intl and their props.
(function () {
	const J = erpnext_iran.jalali;
	const settings = () => (frappe.boot && frappe.boot.erpnext_iran) || {};
	if (parseInt(((frappe.boot && frappe.boot.versions) || {}).frappe) < 16) return;

	// ---- Costing: months come as «1405-09» (overrides/project_periods.py). Read as a date that is a
	// month of the year 1405 AD, which no other date on the desk is.
	const NativeFormat = Intl.DateTimeFormat;
	const monthFormat = (native) => ({
		format: (date) =>
			date instanceof Date && date.getUTCFullYear() < 1700
				? `${J.MONTH_NAMES[date.getUTCMonth()]} ${date.getUTCFullYear()}`
				: native.format(date),
	});
	Intl.DateTimeFormat = new Proxy(NativeFormat, {
		construct(target, [locale, options], newTarget) {
			const o = options || {};
			const isMonth = o.month === "short" && o.year === "2-digit" && o.timeZone === "UTC" && !o.day;
			if (isMonth) return monthFormat(new target(locale, options));
			return Reflect.construct(target, [locale, options], newTarget);
		},
	});

	// The forecast runs from the last month to the month of the expected end date: a Jalali one too
	const Control = frappe.ui.form.ControlVueComponent;
	if (Control) {
		const getProps = Control.prototype.get_props;
		Control.prototype.get_props = function () {
			const props = getProps.apply(this, arguments);
			const end = props.doc && props.doc.expected_end_date;
			if (this.df.options === "erpnext.project_costing" && end && settings().jalali_report_periods) {
				const j = J.fromISO(end);
				const pad = (n) => String(n).padStart(2, "0");
				props.doc = { ...props.doc, expected_end_date: `${j.jy}-${pad(j.jm)}-${pad(j.jd)}` };
			}
			return props;
		};
	}

	// ---- Overview: single days, «12 دی». And the periods of a budget in the "Add budget" dialog.
	if (!window.moment || frappe.boot.lang !== "fa") return;
	const onProject = () =>
		(frappe.get_route_str() || "").startsWith("Form/Project/") && (settings().jalali_display || "Off") !== "Off";
	const format = moment.fn.format;
	const jalali = (m) => J.fromISO(format.call(m.clone().locale("en"), "YYYY-MM-DD"));
	const month = (j) => J.MONTH_NAMES[j.jm - 1];
	// The mark keeps the day before the month in charts, whose text runs from left to right. The year
	// is always there: ERPNext leaves it out where the Gregorian one is clear.
	const day = (j) => `\u200f${j.jd} ${month(j)} ${j.jy}`;
	const FORMATS = {
		"D MMM YYYY": day,
		"D MMM YY": day,
		"D MMM": day,
		"MMM YYYY": (j) => `${month(j)} ${j.jy}`,
		MMM: month,
	};
	moment.fn.format = function (pattern) {
		if (!Object.hasOwn(FORMATS, pattern) || !this.isValid() || !onProject()) return format.apply(this, arguments);
		return FORMATS[pattern](jalali(this));
	};

	// Whether a period is one month, or in one year: asked of its first and last day
	const isSame = moment.fn.isSame;
	moment.fn.isSame = function (other, unit) {
		if (["month", "year"].includes(unit) && moment.isMoment(other) && onProject()) {
			const [from, to] = [jalali(this), jalali(other)];
			if (from.jd === 1 && jalali(other.clone().add(1, "day")).jd === 1) {
				return from.jy === to.jy && (unit === "year" || from.jm === to.jm);
			}
		}
		return isSame.apply(this, arguments);
	};
})();
