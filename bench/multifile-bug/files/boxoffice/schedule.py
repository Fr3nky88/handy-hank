"""Opening days: the theatre is closed on Mondays."""

from .dates import days_in_month, weekday

CLOSED = 0  # Monday


def is_open(day):
    return weekday(day) != CLOSED


def open_days(year, month):
    """The days of the month (1, 2, ...) when the theatre is open."""
    return [d for d in range(1, days_in_month(year, month) + 1) if is_open((year, month, d))]
