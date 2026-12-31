// The look of Frappe HR's employee app (scss/employee_app_look.scss), switched by the setting
// "New Look for the Employee App". The app has no names on its parts, only utility classes, so
// this puts data-ir on the few the stylesheet has to tell apart. Vue keeps working on its own elements:
// none is moved or removed, and the company's mark goes after them.
(function (root) {
	"use strict";

	const document = root.document;
	const html = document.documentElement;
	const J = root.erpnext_iran.jalali;
	const pad = (n) => String(n).padStart(2, "0");

	function today() {
		const now = new Date();
		return J.fromISO(`${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`);
	}

	// The date on the home page is written by the stylesheet
	function writeToday() {
		const j = today();
		html.style.setProperty("--ir-day", `"${j.jd}"`);
		html.style.setProperty(
			"--ir-day-name",
			`"${J.WEEKDAY_NAMES[j.weekday]}\\A ${J.MONTH_NAMES[j.jm - 1]} ${j.jy}"`
		);
	}

	const PAGES = [
		[/\/home$/, "home"],
		[/\/dashboard\/attendance$/, "attendance"],
		[/\/dashboard\/leaves$/, "leaves"],
		[/\/dashboard\/expense-claims$/, "expenses"],
		[/\/dashboard\/salary-slips$/, "salary"],
		[/\/login$/, "login"],
	];

	// page: how to know its first block once its data is there
	const FIRST_BLOCK = {
		home: (el) => el.querySelector("h2"),
		attendance: (el) => el.querySelector(".grid-cols-7"),
		leaves: (el) => el.querySelector("svg, .overflow-x-auto"),
		expenses: (el) => el.querySelector(".gap-4") && !el.querySelector("button"),
		salary: (el) => el.querySelector("button"),
	};

	const name = (el, part) => {
		if (el && el.dataset.ir !== part) el.dataset.ir = part;
	};

	function markPage(page, body) {
		const inner = body.firstElementChild;
		if (!inner) return;
		name(inner, `${page}-page`);
		const first = inner.firstElementChild;
		if (first && FIRST_BLOCK[page](first)) name(first, "top");
		if (page === "home") {
			const links = [...inner.children].find((el) => el.querySelector(":scope > .flex-col > a"));
			name(links, "links");
			if (links) addPartner(body);
		}
		if (page === "attendance") markToday(inner.querySelector(".grid-cols-7"));
	}

	// The company's mark (utils/partner.py) after the page's own block, where Vue leaves it alone
	function addPartner(body) {
		if (root.ir_partner && !body.querySelector(":scope > .ir-partner")) {
			body.insertAdjacentHTML("beforeend", root.ir_partner);
		}
	}

	// The calendar's cells are kept by Vue when the month changes: looked at every time
	function markToday(grid) {
		if (!grid) return;
		const j = today();
		const title = grid.parentElement.querySelector("span");
		const shown = title ? title.textContent.trim().replace(/\s+/g, " ") : "";
		const isThisMonth = shown === `${J.MONTH_NAMES[j.jm - 1]} ${j.jy}`;
		for (const cell of grid.querySelectorAll(".h-8")) {
			const on = isThisMonth && Number(cell.textContent.trim()) === j.jd;
			if (on) name(cell, "today");
			else if (cell.dataset.ir) delete cell.dataset.ir;
		}
	}

	function mark() {
		const found = PAGES.find(([path]) => path.test(root.location.pathname));
		const page = found ? found[1] : "inside";
		if (html.dataset.irPage !== page) html.dataset.irPage = page;
		if (!FIRST_BLOCK[page]) return;
		// Ionic keeps the pages that were visited
		for (const el of document.querySelectorAll("ion-tabs .ion-page:not(.ion-page-hidden)")) {
			const body = el.querySelector(":scope > ion-content > div");
			if (body) markPage(page, body);
		}
	}

	let waiting = false;
	function markSoon() {
		if (waiting) return;
		waiting = true;
		// not requestAnimationFrame: it stops in a tab that is not in front
		setTimeout(() => {
			waiting = false;
			mark();
		}, 0);
	}

	function start() {
		if (!html.classList.contains("ir-look")) return;
		const messages = root.frappe && root.frappe.boot && root.frappe.boot.__messages;
		if (messages && root.frappe.boot.lang === "fa") {
			messages["Hey, {0} 👋"] = "سلام، {0}";
			messages["Frappe HR"] = "پنل کارکنان";
			messages["Login to Frappe HR"] = "ورود کارکنان";
		}
		writeToday();
		document.addEventListener("visibilitychange", () => {
			writeToday();
			markSoon();
		});
		new MutationObserver(markSoon).observe(document.body, {
			childList: true,
			subtree: true,
			characterData: true,
			attributes: true,
			attributeFilter: ["class"],
		});
		mark();
	}

	if (document.readyState === "loading") {
		document.addEventListener("readystatechange", start, { once: true });
	} else start();
})(window);
