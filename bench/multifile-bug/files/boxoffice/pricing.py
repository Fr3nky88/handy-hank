"""Seat prices in cents: the category, the day of the show, children and early booking."""

from . import dates

BASE = {"stalls": 3200, "circle": 2400, "balcony": 1600}
WEEKEND_PERCENT = 125
EARLY_DAYS = 30


def is_weekend(day):
    return dates.weekday(day) >= 5


def seat_price(category, show_day, booked_on, child=False):
    """The price of one seat; show_day and booked_on are (year, month, day) tuples."""
    price = BASE[category]
    if is_weekend(show_day):
        price = price * WEEKEND_PERCENT // 100
    if child:
        price //= 2
    if dates.days_between(booked_on, show_day) >= EARLY_DAYS:
        price = price * 9 // 10
    return price
