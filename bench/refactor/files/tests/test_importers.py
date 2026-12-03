import unittest

from ledger.bank import read_bank
from ledger.card import read_card
from ledger.paypal import read_paypal


class ImportersTest(unittest.TestCase):
    def test_bank(self):
        rows = read_bank('Date,Description,Amount\n2026-03-02,Salary,"2,450.00"\n03/05/2026,Rent,(950)\n')
        self.assertEqual([(t.date, t.cents) for t in rows], [("2026-03-02", 245000), ("2026-03-05", -95000)])

    def test_card(self):
        rows = read_card("Posted,Merchant,Debit,Credit\n4 Mar 2026,Bookshop,23.9,\n2026-03-20,Refund,,$23.90\n")
        self.assertEqual([(t.date, t.cents, t.source) for t in rows], [("2026-03-04", -2390, "card"), ("2026-03-20", 2390, "card")])

    def test_paypal(self):
        rows = read_paypal("Date,Name,Gross,Fee\n2026-03-15,Lamp,45.00,1.65\n2026-03-16,Postage,-6.99,\n")
        self.assertEqual([t.cents for t in rows], [4335, -699])

    def test_bad_values(self):
        with self.assertRaisesRegex(ValueError, "bad amount"):
            read_bank("Date,Description,Amount\n2026-03-02,Salary,12.345\n")
        with self.assertRaisesRegex(ValueError, "bad date"):
            read_paypal("Date,Name,Gross,Fee\n2026-02-30,Lamp,45.00,\n")
