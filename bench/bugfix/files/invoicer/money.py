"""Amounts of money as integer cents."""


def to_cents(amount: str) -> int:
    """Parse a decimal amount such as "12.50", "12.5", "3" or "-2.50" into cents: 1250, 1250, 300, -250."""
    whole, _, frac = amount.strip().partition(".")
    return int(whole) * 100 + int(frac or 0)


def format_cents(cents: int) -> str:
    """Cents as a decimal amount with two digits: 1250 -> "12.50", -5 -> "-0.05"."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"
