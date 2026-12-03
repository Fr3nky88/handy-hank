import unittest

from boxoffice.schedule import is_open, open_days


class ScheduleTest(unittest.TestCase):
    def test_closed_on_mondays(self):
        self.assertFalse(is_open((2026, 11, 23)))
        self.assertTrue(is_open((2026, 11, 22)))
        days = open_days(2026, 11)
        self.assertEqual(len(days), 25)
        self.assertNotIn(2, days)
        self.assertNotIn(30, days)
