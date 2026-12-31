// Frappe HR's shift roster (/hr) by Jalali month, and in Persian.
//
// The roster keeps the first day of a month in a dayjs object and asks it for everything else: its
// days, the month before, the dates to ask the server for. Its dayjs is inside one of its own files,
// out of reach, but that object is handed to the header as a prop, and its methods are shared by all
// dates. So: once the header is there, change the methods, then have the roster make its first of
// the month again. What goes to the server stays Gregorian.
(function (root) {
	"use strict";

	const J = root.erpnext_iran.jalali;
	const dateField = root.erpnext_iran.date_field;
	const document = root.document;
	const pad = (n) => String(n).padStart(2, "0");

	// ---------------------------------------------------------------- the month
	function patchDates(sample) {
		const proto = Object.getPrototypeOf(sample);
		if (proto.$irJalali) return;
		proto.$irJalali = true;

		const original = {};
		for (const name of ["format", "date", "add", "endOf", "daysInMonth"]) original[name] = proto[name];
		const jalali = (d) => J.fromISO(original.format.call(d, "YYYY-MM-DD"));

		// A day of the Jalali month d is in. Marked, so that its own month is Jalali too
		const at = (d, months, day) => {
			const j = jalali(d);
			const index = j.jy * 12 + (j.jm - 1) + months;
			const [jy, jm] = [Math.floor(index / 12), (index % 12) + 1];
			const from = Date.UTC(...((g) => [g.gy, g.gm - 1, g.gd])(J.toGregorian(j.jy, j.jm, j.jd)));
			const to = Date.UTC(...((g) => [g.gy, g.gm - 1, g.gd])(J.toGregorian(jy, jm, day)));
			const result = original.add.call(d, Math.round((to - from) / 86400000), "day");
			result.$irMonth = true;
			return result;
		};

		proto.add = function (n, unit) {
			return unit === "M" ? at(this, Number(n), 1) : original.add.apply(this, arguments);
		};
		proto.date = function (day) {
			return this.$irMonth && day !== undefined ? at(this, 0, day) : original.date.apply(this, arguments);
		};
		proto.daysInMonth = function () {
			if (!this.$irMonth) return original.daysInMonth.call(this);
			const j = jalali(this);
			return J.monthLength(j.jy, j.jm);
		};
		proto.endOf = function (unit) {
			if (!(this.$irMonth && unit === "month")) return original.endOf.apply(this, arguments);
			return original.endOf.call(at(this, 0, this.daysInMonth()), "day");
		};
		// Each part of a title is formatted by itself. "dddd" stays English: the roster compares it
		// with the names of the days to repeat a shift on
		proto.format = function (format) {
			const j = ["MMMM", "ddd", "DD"].includes(format) || (this.$irMonth && format === "YYYY") ? jalali(this) : null;
			if (!j) return original.format.apply(this, arguments);
			return {
				MMMM: J.MONTH_NAMES[j.jm - 1],
				YYYY: String(j.jy),
				ddd: J.WEEKDAY_NAMES[j.weekday],
				DD: String(j.jd),
			}[format];
		};
	}

	// The component that shows the month, in the tree Vue drew into #app
	function findHeader(vnode) {
		if (!vnode || typeof vnode !== "object") return null;
		if (vnode.component) {
			const { props, subTree } = vnode.component;
			if (props.firstOfMonth && vnode.props && vnode.props.onAddToMonth) return vnode;
			return findHeader(subTree);
		}
		if (!Array.isArray(vnode.children)) return null;
		for (const child of vnode.children) {
			const found = findHeader(child);
			if (found) return found;
		}
		return null;
	}

	const monthIndex = (iso) => ((j) => j.jy * 12 + j.jm)(J.fromISO(iso));
	const todayIso = () => {
		const now = new Date();
		return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
	};

	let header = null; // its component
	function takeOverMonth() {
		const app = document.getElementById("app");
		const vnode = findHeader(app && app._vnode);
		if (!vnode) return;
		header = vnode.component;
		const first = header.props.firstOfMonth;
		patchDates(first);
		// It is on the 1st of a Gregorian month, which can be in the Jalali month before today's
		vnode.props.onAddToMonth(monthIndex(todayIso()) - monthIndex(first.format("YYYY-MM-DD")));

		// names for the stylesheet
		const row = vnode.el;
		row.dataset.irPart = "month";
		row.previousElementSibling.dataset.irPart = "title";
		row.parentElement.dataset.irPart = "page";
		if (row.parentElement.previousElementSibling) row.parentElement.previousElementSibling.dataset.irPart = "nav";
	}

	// Today's column is marked, and in view when the table opens
	let hasScrolled = false;
	function markToday() {
		const cells = document.querySelectorAll("[data-ir-part='page'] thead th");
		if (!cells.length) return;
		const today = J.fromISO(todayIso());
		const first = J.fromISO(header.props.firstOfMonth.format("YYYY-MM-DD"));
		const isNow = first.jy === today.jy && first.jm === today.jm;
		header.vnode.el.toggleAttribute("data-ir-now", isNow);
		cells.forEach((cell, i) => {
			const on = isNow && i === today.jd;
			if (cell.hasAttribute("data-ir-today") !== on) cell.toggleAttribute("data-ir-today", on);
		});
		if (hasScrolled || !isNow) return;
		hasScrolled = true;
		const [name, day] = [cells[0], cells[Math.max(today.jd - 1, 1)]].map((el) => el.getBoundingClientRect());
		const isRtl = getComputedStyle(cells[0]).direction === "rtl";
		cells[0].closest("table").parentElement.scrollLeft += isRtl ? day.right - name.left : day.left - name.right;
	}

	// ---------------------------------------------------------------- the words
	const TEXTS = root.ir_texts || {};
	// where the word has another meaning here than in the rest of ERPNext
	if (root.ir_texts) Object.assign(TEXTS, { to: "تا", View: "فهرست‌ها", Create: "ایجاد", WO: "تعطیل" });
	const DATE = /\b\d{4}-\d{2}-\d{2}\b/g;
	const DAYS = { Mon: "دو", Tue: "سه", Wed: "چهار", Thu: "پنج", Fri: "جمعه", Sat: "شنبه", Sun: "یک" };
	const jalaliDate = (iso) => J.format(iso, "D MMMM YYYY") || iso;
	const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

	// "Shift for {0}" as /^Shift for (.+)$/
	const PATTERNS = Object.entries(TEXTS)
		.filter(([text]) => text.includes("{0}"))
		.map(([text, translation]) => [
			new RegExp(`^${escape(text).replace(/\\\{\d\\\}/g, "(.+)")}$`),
			(...found) => translation.replace(/\{(\d)\}/g, (_, i) => found[+i + 1]),
		]);

	function translate(text) {
		const trimmed = text.trim();
		if (!trimmed) return text;
		let result = TEXTS[trimmed];
		if (result === undefined) {
			const pattern = PATTERNS.find(([from]) => from.test(trimmed));
			result = pattern ? trimmed.replace(...pattern) : trimmed;
		}
		result = result.replace(DATE, jalaliDate);
		return result === trimmed ? text : text.replace(trimmed, () => result);
	}

	function fixText(node) {
		const parent = node.parentElement;
		if (!parent || parent.closest("script, style, .ir-date-sheet, .ir-date-text")) return;
		let text = translate(node.data);
		const day = DAYS[text.trim()];
		if (day && root.ir_texts) {
			text = day;
			parent.parentElement.dataset.irDay = node.data.trim(); // the stylesheet puts Saturday first
		}
		// «دی, 1405»
		text = text.replace(/^(\s*\S+), (\d{4}\s*)$/, "$1 $2");
		if (text !== node.data) node.data = text;
	}

	function visit(node) {
		if (node.nodeType === 3) return fixText(node);
		if (node.nodeType !== 1 || node.matches(".ir-date-sheet")) return;
		dateField.takeOverIn(node);
		for (const el of [node, ...node.querySelectorAll("[placeholder]")]) {
			const text = TEXTS[el.getAttribute("placeholder")];
			if (text) el.setAttribute("placeholder", text);
		}
		const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
		const nodes = [];
		while (walker.nextNode()) nodes.push(walker.currentNode);
		nodes.forEach(fixText);
	}

	// ---------------------------------------------------------------- start
	function start() {
		if (!document.getElementById("app")) return;
		if (TEXTS.Roster) document.title = TEXTS.Roster;
		new MutationObserver((records) => {
			if (!header) takeOverMonth();
			for (const record of records) {
				if (record.type === "characterData") fixText(record.target);
				else if (record.type === "attributes") visit(record.target);
				record.addedNodes.forEach(visit);
			}
			if (header) markToday();
		}).observe(document.body, {
			childList: true,
			subtree: true,
			characterData: true,
			attributes: true,
			attributeFilter: ["placeholder"],
		});
		visit(document.body);
	}

	if (document.readyState === "loading") {
		document.addEventListener("readystatechange", start, { once: true });
	} else start();
})(window);
