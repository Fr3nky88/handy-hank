"""Card statements: the columns Posted, Merchant, Debit and Credit (one of the two is filled in)."""

import csv
import io
from datetime import datetime

from .model import Transaction

FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d %b %Y"]


def _to_cents(value):
    raw = value.strip()
    raw = raw.replace(",", "").replace("$", "")
    neg = raw.startswith("(") and raw.endswith(")")
    if neg:
        raw = raw[1:-1]
    if raw.startswith("-"):
        neg = not neg
        raw = raw[1:]
    units, _, decimals = raw.partition(".")
    if not units.isdigit() or len(decimals) > 2 or (decimals and not decimals.isdigit()):
        raise ValueError(f"bad amount: {value!r}")
    total = int(units) * 100 + (int(decimals.ljust(2, "0")) if decimals else 0)
    return -total if neg else total


def _parse_day(value):
    text = value.strip()
    for f in FORMATS:
        try:
            parsed = datetime.strptime(text, f)
        except ValueError:
            continue
        return parsed.strftime("%Y-%m-%d")
    raise ValueError(f"bad date: {value!r}")


def read_card(text):
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        debit, credit = row["Debit"].strip(), row["Credit"].strip()
        if bool(debit) == bool(credit):
            raise ValueError(f"a card line needs a debit or a credit: {row['Merchant'].strip()!r}")
        cents = -_to_cents(debit) if debit else _to_cents(credit)
        out.append(Transaction(_parse_day(row["Posted"]), row["Merchant"].strip(), cents, "card"))
    return out
