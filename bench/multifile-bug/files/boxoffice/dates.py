"""Calendar dates as (year, month, day) tuples, counted in days since 1970-01-01."""

DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year, month):
    return 29 if month == 2 and is_leap(year) else DAYS[month - 1]


def parse(text):
    """'2026-03-01' -> (2026, 3, 1); ValueError for a malformed or impossible date."""
    parts = text.strip().split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"not a date: {text!r}")
    year, month, day = map(int, parts)
    if year < 1970 or not 1 <= month <= 12 or not 1 <= day <= days_in_month(year, month):
        raise ValueError(f"not a date: {text!r}")
    return year, month, day


def day_number(date):
    """Days since 1970-01-01, which is day 0."""
    year, month, day = date
    n = sum(366 if is_leap(y) else 365 for y in range(1970, year))
    n += sum(DAYS[: month - 1])
    if is_leap(year) and month >= 2:
        n += 1  # the leap day
    return n + day - 1


def weekday(date):
    """0 for Monday ... 6 for Sunday."""
    return (day_number(date) + 3) % 7  # 1970-01-01 was a Thursday


def days_between(start, end):
    return day_number(end) - day_number(start)


def label(date):
    """(2026, 3, 1) -> 'Sun 01.03.2026'"""
    year, month, day = date
    return f"{WEEKDAYS[weekday(date)][:3]} {day:02d}.{month:02d}.{year}"
