"""Bank statements: the columns Date, Description and Amount (negative for money out)."""

import csv
import io
from datetime import datetime

from .model import Transaction


def _cents(text):
    s = text.strip().replace("$", "").replace(",", "")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    if s.startswith("-"):
        negative, s = not negative, s[1:]
    whole, _, frac = s.partition(".")
    if not whole.isdigit() or len(frac) > 2 or (frac and not frac.isdigit()):
        raise ValueError(f"bad amount: {text!r}")
    cents = int(whole) * 100 + int(frac.ljust(2, "0"))
    return -cents if negative else cents


def _day(text):
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"bad date: {text!r}")


def read_bank(text):
    rows = csv.DictReader(io.StringIO(text))
    return [Transaction(_day(r["Date"]), r["Description"].strip(), _cents(r["Amount"]), "bank") for r in rows]
