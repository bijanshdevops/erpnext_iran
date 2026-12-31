// A Jalali calendar for <input type="date"> on pages outside the desk: Frappe HR's employee app and
// its shift roster. The input keeps its Gregorian value; the browser's text is hidden by
// scss/date_field.scss, and ours lies on top of it.
(function (root) {
	"use strict";

	const J = root.erpnext_iran.jalali;
	const { monthGrid, WEEKDAY_SHORT } = root.erpnext_iran.jalali_picker;
	const document = root.document;
	const pad = (n) => String(n).padStart(2, "0");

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

	function takeOverIn(node) {
		if (node.matches('input[type="date"]')) takeOver(node);
		node.querySelectorAll('input[type="date"]').forEach(takeOver);
	}

	root.erpnext_iran.date_field = { takeOverIn };
})(window);
