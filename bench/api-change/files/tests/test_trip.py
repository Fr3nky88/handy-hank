import unittest

from tripcalc.places import nearest
from tripcalc.trip import trip_length

TURIN, MILAN, GENOA = "45.0703,7.6869", "45.4642, 9.1900", "44.4056,8.9463"


class TripTest(unittest.TestCase):
    def test_trip_length(self):
        self.assertEqual(trip_length([TURIN, MILAN, GENOA]), 244.8)
        self.assertEqual(trip_length([TURIN, MILAN, GENOA], unit="mi"), 152.1)

    def test_stops_that_do_not_parse_are_skipped(self):
        self.assertEqual(trip_length([TURIN, "n/a", MILAN]), 125.5)

    def test_nearest(self):
        self.assertEqual(nearest("45.1,7.7"), "Turin")
        self.assertIsNone(nearest("somewhere"))
