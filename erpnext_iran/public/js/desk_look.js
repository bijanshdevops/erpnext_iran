// ERPNext 16's desk in the look of scss/desk_look.scss: the class on <html>, today's date on the
// first page (the apps), and the colours of charts, which are drawn by script.
(function () {
	const J = erpnext_iran.jalali;
	const major = () => parseInt(((frappe.boot && frappe.boot.versions) || {}).frappe) || 0;
	const settings = () => (frappe.boot && frappe.boot.erpnext_iran) || {};
	const isOn = () => major() >= 16 && !!settings().desk_look;

	const CHART_COLORS = {
		light: ["#0b5a48", "#e3a008", "#5fae92", "#2f7ea8", "#cf5f45", "#9ac7b5", "#7a6bb0", "#8a9a93"],
		dark: ["#36a585", "#ffc233", "#9fd9c4", "#5fb0dc", "#f08a70", "#5f8f7e", "#a99be0", "#9db1a8"],
	};
	const chartColors = () => CHART_COLORS[document.documentElement.dataset.theme === "dark" ? "dark" : "light"];

	erpnext_iran.today_html = function () {
		const today = frappe.datetime.get_today();
		const j = J.fromISO(today);
		const gregorian = new Intl.DateTimeFormat(frappe.boot.lang === "fa" ? "fa-u-ca-gregory" : "en-GB", {
			day: "numeric",
			month: "long",
			year: "numeric",
			timeZone: "UTC",
		}).format(new Date(`${today}T00:00:00Z`));
		return `<div class="ir-today">
			<span class="ir-day">${j.jd}</span>
			<span class="ir-day-name">${J.WEEKDAY_NAMES[j.weekday]}<br>${J.MONTH_NAMES[j.jm - 1]} ${j.jy}
				<span class="ir-gregorian">${gregorian}</span></span>
		</div>`;
	};

	$(document).on("desktop_screen", () => {
		if (!isOn()) return;
		$("#page-desktop .ir-partner").remove();
		$("#page-desktop .desktop-container").after(settings().partner_html || "");
		if ((settings().jalali_display || "Off") === "Off") return;
		$("#page-desktop .ir-today").remove();
		$("#page-desktop .desktop-container").before(erpnext_iran.today_html());
	});

	function useOurChartColors() {
		if (!frappe.ui.chart || !frappe.ui.chart.with_classic_palette) return;
		const { chart } = frappe.ui;
		// a number card is no chart, and a heatmap's colours are steps of one colour
		const inOurs = (config) =>
			!config || config.type === "number" || /heatmap/.test(config.type || "") || config.palette || [].concat(config.colors || []).some(Boolean)
				? config
				: { ...config, [config.data && !Array.isArray(config.data) ? "colors" : "palette"]: chartColors() };
		frappe.ui.chart = Object.assign((el, config) => chart(el, inOurs(config)), chart);
		frappe.utils.get_chart_palette = chartColors;
	}

	const apply = () => {
		document.documentElement.classList.toggle("ir-desk", isOn());
		// version 15 has other variables and another sidebar: the glass theme is for it
		document.documentElement.classList.toggle("ir-glass", major() < 16 && !!settings().glass_theme);
	};
	apply();
	$(document).on("app_ready", apply);
	if (isOn()) useOurChartColors();
})();
