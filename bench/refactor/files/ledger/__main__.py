import argparse
from pathlib import Path

from .bank import read_bank
from .card import read_card
from .paypal import read_paypal
from .report import configure, report

READERS = {"bank": read_bank, "card": read_card, "paypal": read_paypal}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ledger", description="Monthly totals from bank, card and PayPal statements")
    ap.add_argument("files", nargs="+", help="SOURCE:PATH, where SOURCE is bank, card or paypal")
    ap.add_argument("--currency", default="$", help="currency symbol (default: $)")
    ap.add_argument("--decimal", default=".", help="decimal mark (default: .)")
    args = ap.parse_args(argv)
    configure(args.currency, args.decimal)
    transactions = []
    for item in args.files:
        source, _, path = item.partition(":")
        if source not in READERS:
            ap.error(f"unknown source {source!r} in {item!r}")
        transactions += READERS[source](Path(path).read_text())
    print(report(transactions))


if __name__ == "__main__":
    main()
