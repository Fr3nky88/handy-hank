import unittest

from invoicer.invoice import Invoice
from invoicer.money import format_cents, to_cents


class MoneyTest(unittest.TestCase):
    def test_amounts_with_two_decimals(self):
        self.assertEqual(to_cents("12.50"), 1250)
        self.assertEqual(to_cents("0.99"), 99)

    def test_format(self):
        self.assertEqual(format_cents(1250), "12.50")
        self.assertEqual(format_cents(-5), "-0.05")


class InvoiceTest(unittest.TestCase):
    def test_total_with_a_refund(self):
        invoice = Invoice()
        invoice.add("keyboard", "49.90")
        invoice.add("cable", "7.5")
        invoice.add("refund: cable", "-7.5")
        invoice.add("shipping", "4.99")
        self.assertEqual(invoice.total(), "54.89")
