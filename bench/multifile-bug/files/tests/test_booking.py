import unittest

from boxoffice.booking import Booking
from boxoffice.receipt import receipt


class BookingTest(unittest.TestCase):
    def test_weekday_show_with_a_child(self):
        b = Booking("2026-11-18", booked_on="2026-11-10")  # a Wednesday
        b.add_seat("C4")
        b.add_seat("C5", child=True)
        self.assertEqual(b.total(), 3200 + 1600)

    def test_early_booking(self):
        b = Booking("2026-12-19", booked_on="2026-11-19")  # a Saturday, booked 30 days before
        b.add_seat("m3")
        self.assertEqual(b.total(), 1800)

    def test_sunday_show_in_february(self):
        b = Booking("2028-02-13", booked_on="2028-02-01")
        b.add_seat("H1")
        b.add_seat("H2")
        self.assertEqual(b.total(), 6000)  # two circle seats on a Sunday
        self.assertTrue(receipt(b).startswith("Show: Sun 13.02.2028"))

    def test_a_seat_only_once(self):
        b = Booking("2026-11-18", booked_on="2026-11-10")
        b.add_seat("A1")
        with self.assertRaises(ValueError):
            b.add_seat("a1")
