#!/usr/bin/env bash
# Checks for the multifile-bug task, run in the work dir: the tests pass unchanged; then, against Python's datetime,
# the weekdays and day counts of whole leap and common years, the opening days and booking prices the tests do not try.
here=$(cd "$(dirname "$0")" && pwd)
fail=0
no() { echo "FAIL: $*"; fail=1; }
for f in tests/__init__.py tests/test_dates.py tests/test_schedule.py tests/test_booking.py; do
    cmp -s "$f" "$here/files/$f" || no "$f was changed"
done
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
python3 - <<'PY' || fail=1
import datetime as dt

from boxoffice import dates, schedule
from boxoffice.booking import Booking

bad = []
days = [dt.date(y, 1, 1) + dt.timedelta(n) for y in (2000, 2024, 2026, 2027, 2028) for n in range(366)]
wrong = [d for d in days if dates.weekday((d.year, d.month, d.day)) != d.weekday()]
if wrong:
    bad.append(f"dates.weekday is wrong on {len(wrong)} days, e.g. {wrong[0]}")
pairs = [((2028, 1, 31), (2028, 2, 1)), ((2028, 2, 28), (2028, 3, 1)), ((2027, 12, 31), (2028, 2, 15)),
         ((2028, 2, 10), (2028, 3, 10)), ((2024, 2, 1), (2024, 3, 1)), ((2026, 2, 1), (2026, 3, 1))]  # fmt: skip
for a, b in pairs:
    if dates.days_between(a, b) != (dt.date(*b) - dt.date(*a)).days:
        bad.append(f"dates.days_between{a, b} is wrong")
for y, m in [(2028, 2), (2024, 2), (2028, 3), (2027, 2)]:
    want = [d for d in range(1, 32) if d <= dates.days_in_month(y, m) and dt.date(y, m, d).weekday() != 0]
    if schedule.open_days(y, m) != want:
        bad.append(f"schedule.open_days({y}, {m}) is wrong")
cases = [("2028-02-15", "2028-01-17", "A1", False, 3200), ("2028-02-11", "2028-02-01", "H1", False, 2400),
         ("2024-02-25", "2024-02-20", "B2", True, 2000), ("2028-02-26", "2028-01-27", "L5", False, 1800),
         ("2028-03-05", "2028-02-04", "G9", False, 2700), ("2028-02-28", "2028-01-30", "N1", False, 1600)]  # fmt: skip
for show, booked, seat, child, cents in cases:
    b = Booking(show, booked_on=booked)
    b.add_seat(seat, child=child)
    if b.total() != cents:
        bad.append(f"a booking of {seat} for {show}, booked on {booked}{' (child)' if child else ''}: {b.total()} != {cents}")
for line in bad:
    print("FAIL:", line)
raise SystemExit(1 if bad else 0)
PY
exit $fail
