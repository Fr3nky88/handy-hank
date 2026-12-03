"""A booking as text, one line per seat and a total."""

from .dates import label


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def receipt(booking):
    lines = [f"Show: {label(booking.show_day)}"]
    for seat, child, cents in booking.prices():
        lines.append(f"{seat:<4} {'child' if child else 'adult':<6} {money(cents):>8}")
    lines.append(f"{'Total':<11} {money(booking.total()):>8}")
    return "\n".join(lines)
