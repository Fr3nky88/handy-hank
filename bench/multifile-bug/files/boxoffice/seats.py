"""Seats: a row letter and a seat number, e.g. 'C4'."""

CATEGORIES = {"stalls": "ABCDEF", "circle": "GHIJK", "balcony": "LMNOP"}


def parse_seat(text):
    """'c4' -> ('C', 4); ValueError for a seat that does not exist."""
    text = text.strip().upper()
    row, number = text[:1], text[1:]
    if not row or row not in "".join(CATEGORIES.values()) or not number.isdigit() or not 1 <= int(number) <= 30:
        raise ValueError(f"no such seat: {text!r}")
    return row, int(number)


def category(seat):
    row, _ = parse_seat(seat)
    return next(name for name, rows in CATEGORIES.items() if row in rows)
