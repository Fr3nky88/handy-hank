"""PayPal statements: the columns Date, Name, Gross and Fee (the fee is taken from the gross)."""

import csv
import io
from datetime import datetime

from .model import Transaction


def _money(amount):
    text = amount.strip().replace("$", "").replace(",", "")
    minus = False
    if text[:1] == "(" and text[-1:] == ")":
        text = text[1:-1]
        minus = True
    if text[:1] == "-":
        text = text[1:]
        minus = not minus
    left, _, right = text.partition(".")
    if not left.isdigit() or len(right) > 2 or (right and not right.isdigit()):
        raise ValueError(f"bad amount: {amount!r}")
    value = int(left) * 100 + int(right.ljust(2, "0"))
    return -value if minus else value


def _when(text):
    for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"bad date: {text!r}")


def read_paypal(text):
    result = []
    for r in csv.DictReader(io.StringIO(text)):
        fee = _money(r["Fee"]) if r["Fee"].strip() else 0
        result.append(Transaction(_when(r["Date"]), r["Name"].strip(), _money(r["Gross"]) - fee, "paypal"))
    return result
