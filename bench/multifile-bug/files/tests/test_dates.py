import unittest

from boxoffice.dates import days_in_month, is_leap, label, parse, weekday


class DatesTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse(" 2026-03-01 "), (2026, 3, 1))
        for bad in ["2026-02-29", "2026-13-01", "2026-3", "yesterday"]:
            with self.assertRaises(ValueError):
                parse(bad)

    def test_leap_years(self):
        self.assertTrue(is_leap(2028) and is_leap(2000))
        self.assertFalse(is_leap(2026) or is_leap(1900))
        self.assertEqual(days_in_month(2028, 2), 29)
        self.assertEqual(days_in_month(2026, 2), 28)

    def test_weekday(self):
        self.assertEqual(weekday((1970, 1, 1)), 3)
        self.assertEqual(weekday((2026, 12, 3)), 3)
        self.assertEqual(label((2026, 11, 22)), "Sun 22.11.2026")
