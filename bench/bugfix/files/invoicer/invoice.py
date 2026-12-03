"""An invoice: lines with a description and an amount, and their total."""

from .money import format_cents, to_cents


class Invoice:
    def __init__(self):
        self.lines = []

    def add(self, description: str, amount: str) -> None:
        """Add a line; a refund has a negative amount."""
        self.lines.append((description, to_cents(amount)))

    def total(self) -> str:
        return format_cents(sum(cents for _, cents in self.lines))
