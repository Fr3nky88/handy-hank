"""The total of each month and the net total, as text."""

SETTINGS = {"currency": "$", "decimal": "."}


def configure(currency="$", decimal="."):
    """Set the currency symbol and the decimal mark of every report from now on."""
    SETTINGS["currency"] = currency
    SETTINGS["decimal"] = decimal


def money(cents):
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{SETTINGS['currency']}{whole}{SETTINGS['decimal']}{rest:02d}"


def month_lines(transactions):
    totals = {}
    for t in transactions:
        totals[t.date[:7]] = totals.get(t.date[:7], 0) + t.cents
    return [f"{month}  {money(cents):>12}" for month, cents in sorted(totals.items())]


def report(transactions):
    net = sum(t.cents for t in transactions)
    return "\n".join(["Month    " + "Total".rjust(12), *month_lines(transactions), f"Net      {money(net):>12}"])
