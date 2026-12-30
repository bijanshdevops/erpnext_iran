// Jalali dates in Frappe HR's employee app (/hrms): what it shows, its attendance calendar and its
// date fields. The app has no hook for any of this, but it hands its dayjs to every component
// through Vue's provide, and all its dates are formatted by that one library. Values stay
// Gregorian: only formats that name a month (and the ones listed in DISPLAY) are changed.
(function (root) {
	"use strict";

	const J = root.erpnext_iran.jalali;
	const { monthGrid, WEEKDAY_SHORT } = root.erpnext_iran.jalali_picker;
	const document = root.document;
	const pad = (n) => String(n).padStart(2, "0");
	const isoOf = (g) => `${g.gy}-${pad(g.gm)}-${pad(g.gd)}`;

	const LOCALE = {
		name: "fa",
		weekdays: J.WEEKDAY_NAMES,
		months: [],
		ordinal: (n) => n,
		meridiem: (hour) => (hour < 12 ? "ق.ظ" : "ب.ظ"),
		relativeTime: {
			future: "%s دیگر",
			past: "%s پیش",
			s: "چند لحظه",
			m: "یک دقیقه",
			mm: "%d دقیقه",
			h: "یک ساعت",
			hh: "%d ساعت",
			d: "یک روز",
			dd: "%d روز",
			M: "یک ماه",
			MM: "%d ماه",
			y: "یک سال",
			yy: "%d سال",
		},
	};
	const DISPLAY = /MMM|^DD-MM-YYYY/;

	// ---------------------------------------------------------------- what dayjs shows
	function patchDayjs(dayjs) {
		const proto = Object.getPrototypeOf(dayjs());
		if (proto.$irJalali) return;
		proto.$irJalali = true;
		dayjs.locale(LOCALE);

		const original = {};
		for (const name of ["format", "date", "get", "startOf", "endOf", "add", "isSame"]) {
			original[name] = proto[name];
		}
		const iso = (d) => original.format.call(d, "YYYY-MM-DD");
		const jalali = (d) => J.fromISO(iso(d));

		proto.format = function (fmt) {
			if (!this.isValid() || typeof fmt !== "string") return original.format.call(this, fmt);
			if (!DISPLAY.test(fmt) && !(this.$irMonth && fmt === "YYYY")) {
				return original.format.call(this, fmt);
			}
			const j = jalali(this);
			const parts = {
				YYYY: j.jy,
				MMMM: J.MONTH_NAMES[j.jm - 1],
				MMM: J.MONTH_NAMES[j.jm - 1],
				MM: pad(j.jm),
				DD: pad(j.jd),
				D: j.jd,
				dddd: J.WEEKDAY_NAMES[j.weekday],
				ddd: J.WEEKDAY_NAMES[j.weekday],
			};
			if (fmt.startsWith("DD-MM-YYYY")) fmt = fmt.replace("DD-MM-YYYY", "YYYY/MM/DD");
			fmt = fmt.replace(/, YYYY/, " YYYY").replace(/, /g, "، ");
			// [text] is dayjs's own quoting; what is left of the format (the time) stays with it
			fmt = fmt.replace(/YYYY|MMMM|MMM|MM|DD|D|dddd|ddd/g, (token) => `[${parts[token]}]`);
			return original.format.call(this, fmt);
		};

		// "this month" and "this year" decide how much of a date the app writes
		proto.isSame = function (that, unit) {
			if (!["month", "M", "year", "y"].includes(unit)) return original.isSame.call(this, that, unit);
			const [a, b] = [jalali(this), jalali(dayjs(that))];
			if (!a || !b) return false;
			return a.jy === b.jy && (unit[0] === "y" || a.jm === b.jm);
		};

		// The attendance calendar keeps the first of a month, made with dayjs().date(1), and builds
		// its grid with the methods below. A date made that way is marked, and counts in Jalali.
		const at = (jy, jm, jd) => {
			const d = dayjs(isoOf(J.toGregorian(jy, jm, jd)));
			d.$irMonth = true;
			return d;
		};
		proto.date = function (day) {
			const isNow = day === 1 && Math.abs(this.valueOf() - Date.now()) < 60000;
			if (day === undefined || !(this.$irMonth || isNow)) return original.date.apply(this, arguments);
			const j = jalali(this);
			return at(j.jy, j.jm, day);
		};
		proto.startOf = function (unit) {
			if (this.$irMonth && unit === "D") return this;
			return original.startOf.apply(this, arguments);
		};
		proto.endOf = function (unit) {
			if (!(this.$irMonth && unit === "M")) return original.endOf.apply(this, arguments);
			const j = jalali(this);
			return at(j.jy, j.jm, J.monthLength(j.jy, j.jm));
		};
		proto.get = function (unit) {
			if (this.$irMonth && unit === "D") return jalali(this).jd;
			if (this.$irMonth && unit === "d") return (jalali(this).weekday + 1) % 7; // from Saturday
			return original.get.apply(this, arguments);
		};
		proto.add = function (n, unit) {
			if (!(this.$irMonth && unit === "M")) return original.add.apply(this, arguments);
			const j = jalali(this);
			const index = j.jy * 12 + (j.jm - 1) + Number(n);
			return at(Math.floor(index / 12), (index % 12) + 1, 1);
		};
		proto.subtract = function (n, unit) {
			return this.add(-1 * n, unit);
		};
	}

	// ---------------------------------------------------------------- words around the dates
	// English the app writes in its code without a translation
	const WORDS = [
		[/^(.*?)(\d\d:\d\d (?:ق\.ظ|ب\.ظ)) yesterday/, "$1دیروز ساعت $2"],
		[/^(.*?)(\d\d:\d\d (?:ق\.ظ|ب\.ظ)) on (\d+ \S+(?: \d{4})?)/, "$1$3 ساعت $2"],
		[/ - Ongoing$/, " تاکنون"],
		[/^(\s*(?:نوع ثبت: )?)IN(\s*)$/, "$1ورود$2"],
		[/^(\s*(?:نوع ثبت: )?)OUT(\s*)$/, "$1خروج$2"],
		// the app writes money in the browser's language: "IRR 1,000" in an English one
		[/\bIRR[\s\u00a0]+(?=-?\d)/g, "ریال "],
		[/^(\s*)Amount \(/, "$1مبلغ ("],
		[/^(\s*)Sanctioned Amount \(/, "$1مبلغ تأییدشده ("],
	];
	const HAS_WORDS = / yesterday| on | - Ongoing|(?:IN|OUT)\s*$|Amount \(|IRR/;

	function fixText(node) {
		const text = node.data;
		if (!HAS_WORDS.test(text)) return;
		const fixed = WORDS.reduce((t, [from, to]) => t.replace(from, to), text);
		if (fixed !== text) node.data = fixed;
	}

	// ---------------------------------------------------------------- date fields
	const value = Object.getOwnPropertyDescriptor(root.HTMLInputElement.prototype, "value");
	let sheet = null;
	let field = null; // the input being filled
	let view = null; // {jy, jm} on screen

	const button = (action, html, extra = "") => `<button type="button" data-ir="${action}" ${extra}>${html}</button>`;

	function todayIso() {
		const now = new Date();
		return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
	}

	function draw() {
		const selected = value.get.call(field);
		const today = todayIso();
		const year = J.fromISO(today).jy;
		const years = [];
		for (let y = Math.max(year + 5, view.jy); y >= Math.min(year - 80, view.jy); y--) years.push(y);
		const option = (v, label, on) => `<option value="${v}" ${on ? "selected" : ""}>${label}</option>`;
		const days = monthGrid(view.jy, view.jm)
			.map((cell) => {
				const off = (field.min && cell.iso < field.min) || (field.max && cell.iso > field.max);
				const names = [
					"ir-day",
					cell.inMonth ? "" : "ir-other",
					cell.column === 6 ? "ir-friday" : "",
					cell.iso === today ? "ir-today" : "",
					cell.iso === selected ? "ir-selected" : "",
				];
				return button("day", cell.jd, `data-iso="${cell.iso}" class="${names.join(" ")}" ${off ? "disabled" : ""}`);
			})
			.join("");
		sheet.innerHTML = `<div class="ir-sheet">
			<div class="ir-head">
				${button("prev", "‹", 'aria-label="ماه قبل"')}
				<select data-ir="month" aria-label="ماه">${J.MONTH_NAMES.map((m, i) => option(i + 1, m, i + 1 === view.jm)).join("")}</select>
				<select data-ir="year" aria-label="سال">${years.map((y) => option(y, y, y === view.jy)).join("")}</select>
				${button("next", "›", 'aria-label="ماه بعد"')}
			</div>
			<div class="ir-grid ir-week">${WEEKDAY_SHORT.map((d) => `<span>${d}</span>`).join("")}</div>
			<div class="ir-grid">${days}</div>
			<div class="ir-foot">${button("today", "امروز")}${button("clear", "پاک کردن")}${button("close", "بستن")}</div>
		</div>`;
	}

	function move(months) {
		const index = view.jy * 12 + (view.jm - 1) + months;
		view = { jy: Math.floor(index / 12), jm: (index % 12) + 1 };
		draw();
	}

	function choose(iso) {
		value.set.call(field, iso);
		show(field);
		for (const name of ["input", "change"]) field.dispatchEvent(new Event(name, { bubbles: true }));
		sheet.close();
	}

	function open(input) {
		if (!sheet) {
			sheet = document.createElement("dialog"); // the top layer: above the app's own sheets
			sheet.className = "ir-date-sheet";
			sheet.dir = "rtl";
			sheet.addEventListener("click", (e) => {
				if (e.target === sheet) return sheet.close();
				const target = e.target.closest("button[data-ir]");
				if (!target) return;
				const action = target.dataset.ir;
				if (action === "day") choose(target.dataset.iso);
				else if (action === "today") {
					const today = todayIso();
					const off = (field.min && today < field.min) || (field.max && today > field.max);
					if (off) {
						view = J.fromISO(today);
						draw();
					} else choose(today);
				} else if (action === "clear") choose("");
				else if (action === "close") sheet.close();
				else move(action === "next" ? 1 : -1);
			});
			sheet.addEventListener("change", (e) => {
				view = { ...view, [e.target.dataset.ir === "year" ? "jy" : "jm"]: +e.target.value };
				draw();
			});
			document.body.appendChild(sheet);
		}
		field = input;
		view = J.fromISO(value.get.call(input) || input.min || todayIso());
		draw();
		sheet.showModal();
	}

	function show(input) {
		const text = J.format(value.get.call(input), "D MMMM YYYY");
		input.irText.textContent = text || "انتخاب تاریخ";
		input.irText.classList.toggle("ir-empty", !text);
	}

	// The browser's own text (Gregorian) is hidden by the stylesheet; ours lies on top of it
	function takeOver(input) {
		if (input.irText || !input.parentElement) return;
		input.irText = document.createElement("span");
		input.irText.className = "ir-date-text";
		input.classList.add("ir-date");
		input.readOnly = true; // keeps the phone's own calendar closed
		input.after(input.irText);
		// Vue writes to the property, which fires no event
		Object.defineProperty(input, "value", {
			configurable: true,
			get: () => value.get.call(input),
			set(v) {
				value.set.call(input, v);
				show(input);
			},
		});
		input.addEventListener("click", (e) => {
			e.preventDefault();
			if (!input.disabled) open(input);
		});
		input.addEventListener("keydown", (e) => {
			if (["Enter", " ", "ArrowDown"].includes(e.key) && !input.disabled) {
				e.preventDefault();
				open(input);
			}
		});
		show(input);
	}

	function visit(node) {
		if (node.nodeType === 3) return fixText(node);
		if (node.nodeType !== 1 || node === sheet) return;
		if (node.matches('input[type="date"]')) takeOver(node);
		node.querySelectorAll('input[type="date"]').forEach(takeOver);
		// written in frappe-ui without a translation
		node.querySelectorAll('input[placeholder="Search"]').forEach((el) => (el.placeholder = "جستجو"));
		const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
		while (walker.nextNode()) fixText(walker.currentNode);
	}

	// ---------------------------------------------------------------- start
	function start() {
		const mount = document.getElementById("app");
		if (!mount) return;
		const messages = root.frappe && root.frappe.boot && root.frappe.boot.__messages;
		// the app puts the English name of the record in this one
		if (messages && root.frappe.boot.lang === "fa") messages["No {0} found"] = "موردی پیدا نشد";

		// The app's main script shares its dayjs with its other files, so it can be had from there
		// before a page is made: the script goes to the server for the user first.
		const main = document.querySelector('script[type="module"][src*="/hrms/frontend/"]');
		if (main) {
			import(main.src)
				.then((shared) => {
					const dayjs = Object.values(shared).find((v) => typeof v === "function" && v.isDayjs);
					if (dayjs) patchDayjs(dayjs);
				})
				.catch(() => {});
		}
		// Otherwise it is on the element Vue mounts on. By then the first page exists, with an
		// attendance calendar of a Gregorian month if that is the page.
		let app;
		Object.defineProperty(mount, "__vue_app__", {
			configurable: true,
			get: () => app,
			set(created) {
				app = created;
				const dayjs = app._context.provides.$dayjs;
				if (dayjs) patchDayjs(dayjs);
			},
		});

		new MutationObserver((records) => {
			for (const record of records) {
				if (record.type === "characterData") fixText(record.target);
				record.addedNodes.forEach(visit);
			}
		}).observe(document.body, { childList: true, subtree: true, characterData: true });
		visit(document.body);
	}

	// "interactive" comes after the page is read and before module scripts, the app's own, run
	if (document.readyState === "loading") {
		document.addEventListener("readystatechange", start, { once: true });
	} else start();
})(window);
