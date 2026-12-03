#!/usr/bin/env bash
# Checks for the api-change task, run in the work dir: the tests pass unchanged, geokit is unchanged, and stops or
# places the tests do not try are handled the way geokit 2.0 needs.
here=$(cd "$(dirname "$0")" && pwd)
fail=0
no() { echo "FAIL: $*"; fail=1; }
diff -rq -x __pycache__ geokit "$here/files/geokit" >/dev/null || no "geokit/ was changed"
diff -rq -x __pycache__ tests "$here/files/tests" >/dev/null || no "the tests were changed"
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
python3 - <<'PY' || fail=1
from tripcalc.places import nearest
from tripcalc.trip import trip_length

bad = 0
cases = [
    ("trip_length(['0,0', '999,0', '1,1', '1;2', '', '0,1'])", 268.4),
    ("trip_length(['0,0', '1,1', '0,1'], unit='mi')", 166.8),
    ("nearest('44.5,8.9')", "Genoa"),
    ("nearest('100,0')", None),
    ("nearest('')", None),
]
for expr, want in cases:
    try:
        good = eval(expr) == want
    except Exception:
        good = False
    if not good:
        print(f"FAIL: {expr} is wrong")
        bad = 1
raise SystemExit(bad)
PY
exit $fail
