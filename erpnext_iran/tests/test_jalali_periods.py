import datetime
import unittest

from erpnext_iran.utils import jalali
from erpnext_iran.utils.jalali_periods import (
	add_jalali_months,
	day_label,
	jalali_periods,
	month_span_label,
	period_around,
	period_key,
	period_ranges,
	range_label,
	season_label,
	season_range,
	split_at,
	year_label,
)

D = datetime.date


class TestJalaliPeriods(unittest.TestCase):
	def test_period_around(self):
		self.assertEqual(period_around(D(2026, 1, 25), 1), (D(2026, 1, 21), D(2026, 2, 19)))  # Bahman 1404
		self.assertEqual(period_around(D(2026, 12, 30), 3), (D(2026, 12, 22), D(2027, 3, 20)))  # winter 1405
		self.assertEqual(period_around(D(2026, 12, 30), 12), (D(2026, 3, 21), D(2027, 3, 20)))
		self.assertEqual(period_around(D(2025, 3, 20), 1), (D(2025, 2, 19), D(2025, 3, 20)))  # leap Esfand
		self.assertEqual(day_label(D(2026, 12, 30)), "9 دی 1405")
		self.assertEqual(season_label(D(2026, 12, 30)), "زمستان 1405")

	def test_add_months(self):
		self.assertEqual(add_jalali_months(1405, 1, 1), (1405, 2))
		self.assertEqual(add_jalali_months(1405, 12, 1), (1406, 1))
		self.assertEqual(add_jalali_months(1405, 11, 3), (1406, 2))
		self.assertEqual(add_jalali_months(1405, 1, 12), (1406, 1))

	def test_monthly_fiscal_year(self):
		start, end = jalali.jalali_year_range(1405)
		periods = jalali_periods(start, end, 1)
		self.assertEqual(len(periods), 12)
		self.assertEqual(periods[0], (D(2026, 3, 21), D(2026, 4, 20)))  # Farvardin, 31 days
		self.assertEqual(periods[1], (D(2026, 4, 21), D(2026, 5, 21)))  # Ordibehesht
		self.assertEqual(periods[6], (D(2026, 9, 23), D(2026, 10, 22)))  # Mehr, 30 days
		self.assertEqual(periods[-1], (D(2027, 2, 20), D(2027, 3, 20)))  # Esfand, 29 days (1405)
		for (_, prev_end), (next_start, _) in zip(periods, periods[1:]):
			self.assertEqual(next_start - prev_end, datetime.timedelta(days=1))
		for i, (f, t) in enumerate(periods, start=1):
			self.assertEqual(jalali.to_jalali(f), (1405, i, 1))
			self.assertEqual(jalali.to_jalali(t), (1405, i, jalali.jalali_month_length(1405, i)))

	def test_leap_year_esfand(self):
		start, end = jalali.jalali_year_range(1403)
		self.assertEqual(jalali_periods(start, end, 1)[-1], (D(2025, 2, 19), D(2025, 3, 20)))  # 30 days

	def test_quarterly_and_half_yearly(self):
		start, end = jalali.jalali_year_range(1405)
		quarters = jalali_periods(start, end, 3)
		self.assertEqual([jalali.to_jalali(f)[1] for f, _ in quarters], [1, 4, 7, 10])
		self.assertEqual(quarters[1], (D(2026, 6, 22), D(2026, 9, 22)))  # Tir - Shahrivar
		self.assertEqual(len(jalali_periods(start, end, 6)), 2)

	def test_date_range_starting_mid_month(self):
		periods = jalali_periods(D(2026, 10, 25), D(2026, 12, 31), 1)  # 3 Aban .. 10 Dey 1405
		self.assertEqual(periods[0], (D(2026, 10, 25), D(2026, 11, 21)))  # rest of Aban
		self.assertEqual(periods[1], (D(2026, 11, 22), D(2026, 12, 21)))  # Azar
		self.assertEqual(periods[2], (D(2026, 12, 22), D(2026, 12, 31)))  # Dey, cut at end

	def test_labels_and_keys(self):
		self.assertEqual(period_key(D(2026, 4, 20)), "j1405_01")
		self.assertEqual(range_label(D(2026, 3, 21), D(2026, 4, 20)), "فروردین 1405")
		self.assertEqual(range_label(D(2026, 3, 21), D(2026, 6, 21)), "فروردین 1405 - خرداد 1405")
		self.assertEqual(year_label(D(2026, 3, 21), D(2027, 3, 20)), "1405")
		self.assertEqual(year_label(D(2025, 3, 21), D(2027, 3, 20)), "1404-1405")
		start, end = jalali.jalali_year_range(1405)
		keys = [period_key(t) for _, t in jalali_periods(start, end, 1)]
		self.assertEqual(len(keys), len(set(keys)))


class TestTrendPeriods(unittest.TestCase):
	def test_whole_months_that_hold_the_dates(self):
		self.assertEqual(
			period_ranges(D(2026, 12, 1), D(2027, 1, 31), 1),
			[
				(D(2026, 11, 22), D(2026, 12, 21)),  # Azar, from its first day
				(D(2026, 12, 22), D(2027, 1, 20)),  # Dey
				(D(2027, 1, 21), D(2027, 1, 31)),  # Bahman, cut at the end
			],
		)
		self.assertEqual(period_ranges(D(2026, 12, 21), D(2026, 12, 22), 3)[0][0], D(2026, 9, 23))

	def test_span_labels(self):
		azar = (D(2026, 11, 22), D(2026, 12, 21))
		self.assertEqual(month_span_label(*azar), "آذر 1405")
		self.assertEqual(month_span_label(*azar, with_year=False), "آذر")
		self.assertEqual(month_span_label(*season_range(1405, 4), with_year=False), "زمستان")
		half = (D(2026, 3, 21), D(2026, 9, 22))
		self.assertEqual(month_span_label(*half), "فروردین - شهریور 1405")
		self.assertEqual(month_span_label(D(2026, 1, 1), D(2026, 3, 20)), "دی - اسفند 1404")  # not whole
		self.assertEqual(month_span_label(D(2026, 1, 21), D(2026, 4, 20)), "بهمن 1404 - فروردین 1405")


class TestSeasonRange(unittest.TestCase):
	def test_seasons_of_1405(self):
		self.assertEqual(season_range(1405, 1), (D(2026, 3, 21), D(2026, 6, 21)))  # Farvardin to Khordad 31
		self.assertEqual(season_range(1405, 2), (D(2026, 6, 22), D(2026, 9, 22)))  # Tir to Shahrivar 31
		self.assertEqual(season_range(1405, 3), (D(2026, 9, 23), D(2026, 12, 21)))  # Mehr to Azar 30
		self.assertEqual(season_range(1405, 4), (D(2026, 12, 22), D(2027, 3, 20)))  # Dey to Esfand 29

	def test_winter_of_leap_year(self):
		self.assertTrue(jalali.is_leap_jalali_year(1403))
		start, end = season_range(1403, 4)
		self.assertEqual(jalali.to_jalali(end), (1403, 12, 30))
		self.assertEqual(end, jalali.jalali_year_range(1403)[1])

	def test_split_at_fiscal_year_end(self):
		def year_end(date):  # fiscal years ending on 30 June and 31 December
			return D(date.year, 6, 30) if date <= D(date.year, 6, 30) else D(date.year, 12, 31)

		self.assertEqual(
			split_at([(D(2026, 3, 21), D(2026, 6, 21)), (D(2026, 6, 22), D(2026, 9, 22))], year_end),
			[
				(D(2026, 3, 21), D(2026, 6, 21)),
				(D(2026, 6, 22), D(2026, 6, 30)),
				(D(2026, 7, 1), D(2026, 9, 22)),
			],
		)
