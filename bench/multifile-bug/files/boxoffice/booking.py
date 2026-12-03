"""A booking: seats for one show, with its total."""

from . import pricing, seats
from .dates import parse


class Booking:
    def __init__(self, show_day, booked_on):
        self.show_day = parse(show_day)
        self.booked_on = parse(booked_on)
        if self.booked_on > self.show_day:
            raise ValueError("booked after the show")
        self.seats = []  # (seat, child)

    def add_seat(self, seat, child=False):
        seats.parse_seat(seat)
        if any(s == seat.strip().upper() for s, _ in self.seats):
            raise ValueError(f"seat {seat} is already in the booking")
        self.seats.append((seat.strip().upper(), child))

    def prices(self):
        """[(seat, child, cents)] in the order the seats were added."""
        return [
            (seat, child, pricing.seat_price(seats.category(seat), self.show_day, self.booked_on, child))
            for seat, child in self.seats
        ]

    def total(self):
        return sum(cents for _, _, cents in self.prices())
