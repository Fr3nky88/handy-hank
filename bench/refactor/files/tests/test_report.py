import unittest

from ledger.model import Transaction
from ledger.report import configure, money, report

TXS = [Transaction("2026-03-02", "Salary", 245000, "bank"), Transaction("2026-03-05", "Rent", -95000, "bank"),
       Transaction("2026-04-01", "Train", -11240, "card")]  # fmt: skip


class ReportTest(unittest.TestCase):
    def tearDown(self):
        configure()

    def test_money(self):
        self.assertEqual(money(123456), "$1234.56")
        self.assertEqual(money(-5), "-$0.05")

    def test_report(self):
        lines = report(TXS).splitlines()
        self.assertEqual(lines[1], "2026-03      $1500.00")
        self.assertEqual(lines[-1], "Net          $1387.60")

    def test_other_currency(self):
        configure("EUR ", ",")
        self.assertEqual(report(TXS).splitlines()[2], "2026-04   -EUR 112,40")
