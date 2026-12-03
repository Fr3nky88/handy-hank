# boxoffice

Ticket prices and opening days of a small theatre.

- Seats: rows A-F are stalls, G-K circle, L-P balcony; a seat is a row letter and a number, e.g. `C4`.
- Prices: stalls 32.00, circle 24.00, balcony 16.00. Shows on a Saturday or a Sunday cost 25% more. A child pays
  half. A seat booked 30 days or more before the show costs 10% less.
- The theatre is closed on Mondays.

Amounts are integer cents; dates are `YYYY-MM-DD` texts or `(year, month, day)` tuples. Tests:
`python3 -m unittest -q`
