import unittest
from decimal import Decimal

from tektribe_ledger import dates, money
from tektribe_ledger.money import MoneyError


class ParseMoney(unittest.TestCase):
    def test_plain_amounts_become_whole_cents(self):
        cases = {"12": 1200, "12.5": 1250, "12.50": 1250, "0.01": 1, "1,234.56": 123456, "$7.05": 705,
                 " 3.10 ": 310, "€2": 200, "12.500": 1250}
        for text, cents in cases.items():
            with self.subTest(text=text):
                v = money.parse_money(text)
                self.assertEqual(v, cents)
                self.assertIs(type(v), int)

    def test_float_like_values_are_exact(self):
        # 0.1 + 0.2 style traps: typed text never goes through float
        self.assertEqual(money.parse_money("0.29"), 29)
        self.assertEqual(money.parse_money("1.15"), 115)
        self.assertEqual(sum(money.parse_money("0.10") for _ in range(3)), 30)

    def test_refuses_bad_input_in_plain_words(self):
        for text, words in [("", "type"), ("abc", "number"), ("-5", "below zero"), ("1.234", "2 decimal"),
                            ("0", "zero"), ("nan", "number"), ("1e30", "too large")]:
            with self.subTest(text=text), self.assertRaises(MoneyError) as cm:
                money.parse_money(text)
            self.assertIn(words, str(cm.exception))

    def test_negative_when_allowed_and_brackets(self):
        self.assertEqual(money.parse_money("-5.25", allow_negative=True), -525)
        self.assertEqual(money.parse_money("(5.25)", allow_negative=True), -525)

    def test_custom_symbol(self):
        self.assertEqual(money.parse_money("R 12.40", symbol="R"), 1240)


class Rounding(unittest.TestCase):
    def test_line_totals_round_half_up_once(self):
        self.assertEqual(money.line_total(Decimal("1.5"), 1299), 1949)        # 1948.5 -> 1949
        self.assertEqual(money.line_total(Decimal("0.333"), 100), 33)          # 33.3 -> 33
        self.assertEqual(money.line_total(Decimal("0.335"), 100), 34)          # 33.5 -> 34
        self.assertEqual(money.line_total(Decimal("3"), 333), 999)

    def test_tax(self):
        self.assertEqual(money.tax_on(11794, Decimal("8.875")), 1047)          # 1046.7175
        self.assertEqual(money.tax_on(1000, Decimal("0")), 0)
        self.assertEqual(money.tax_on(5, Decimal("10")), 1)                    # 0.5 -> 1
        self.assertEqual(money.tax_on(4, Decimal("10")), 0)

    def test_rates_and_quantities(self):
        self.assertEqual(money.parse_rate("8.875%"), Decimal("8.875"))
        self.assertEqual(money.parse_rate(""), 0)
        self.assertEqual(money.parse_qty("1.5"), Decimal("1.5"))
        for bad in ("0", "1.2345", "-1"):
            with self.subTest(bad=bad), self.assertRaises(MoneyError):
                money.parse_qty(bad)
        with self.assertRaises(MoneyError):
            money.parse_rate("101")


class Format(unittest.TestCase):
    def test_fmt_and_plain(self):
        self.assertEqual(money.fmt(123456, "$"), "$1,234.56")
        self.assertEqual(money.fmt(-500, "€"), "-€5.00")
        self.assertEqual(money.fmt(7, "£"), "£0.07")
        self.assertEqual(money.plain(-1), "-0.01")
        self.assertEqual(money.plain(100000000), "1000000.00")
        self.assertEqual(money.fmt_qty(Decimal("1.500")), "1.5")
        self.assertEqual(money.fmt_qty(Decimal("10")), "10")

    def test_round_trip(self):
        for c in (0, 1, 99, 100, 123456789, 10**12):
            self.assertEqual(money.parse_money(money.plain(c), allow_zero=True), c)


class Dates(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(dates.parse_date("2026-12-6"), "2026-12-06")
        self.assertEqual(dates.parse_date("2026/1/31"), "2026-01-31")
        self.assertEqual(dates.parse_date("12/6/2026", "MDY"), "2026-12-06")
        self.assertEqual(dates.parse_date("6.12.26", "DMY"), "2026-12-06")
        self.assertEqual(dates.parse_date("today"), dates.today())
        for bad in ("", "2026-02-30", "12/6/2026", "soon"):
            with self.subTest(bad=bad), self.assertRaises(dates.DateError):
                dates.parse_date(bad)

    def test_ranges(self):
        self.assertEqual(dates.month_range("2026-02-14"), ("2026-02-01", "2026-02-28"))
        self.assertEqual(dates.month_range("2028-02-14"), ("2028-02-01", "2028-02-29"))
        self.assertEqual(dates.last_month_range("2026-01-10"), ("2025-12-01", "2025-12-31"))
        self.assertEqual(dates.year_range("2026-07-01"), ("2026-01-01", "2026-12-31"))
        self.assertEqual(dates.preset_range("Everything"), dates.ALL_TIME)


if __name__ == "__main__":
    unittest.main()
