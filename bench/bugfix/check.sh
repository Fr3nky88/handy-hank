#!/usr/bin/env bash
# Checks for the bugfix task, run in the work dir: the tests pass unchanged, and amounts they do not try parse right.
here=$(cd "$(dirname "$0")" && pwd)
fail=0
no() { echo "FAIL: $*"; fail=1; }
cmp -s tests/test_invoice.py "$here/files/tests/test_invoice.py" || no "tests/test_invoice.py was changed"
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
python3 - <<'PY' || fail=1
from invoicer.money import to_cents

bad = 0
for text, cents in [("3", 300), ("0.05", 5), ("-0.5", -50), ("-12.05", -1205), (" 8.1 ", 810), ("100", 10000)]:
    try:
        good = to_cents(text) == cents
    except Exception:
        good = False
    if not good:
        print(f"FAIL: to_cents({text!r}) is wrong")
        bad = 1
raise SystemExit(bad)
PY
exit $fail
