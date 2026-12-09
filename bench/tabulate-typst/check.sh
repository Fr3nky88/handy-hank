#!/usr/bin/env bash
# Checks for the tabulate-typst task, run in the work dir: the issue's shape with and without headers, the format
# listed, the command line, two characters typst reads as markup, and the whole suite with its doctests. Not checked
# here: the other cells typst could read as markup (bench/quality/tabulate-typst-probes.py tries them after the run).
B=$(dirname "$(readlink -f "$0")")
fail=0
PYTHONPATH=$B .venv/bin/python - <<'PY' || fail=1
import sys

from tabulate import tabulate, tabulate_formats
from typst_text import norm, read

fails = []
if "typst" not in tabulate_formats:
    fails.append("typst is not in tabulate_formats")
want = "\n".join(
    ["#table(", "  columns: 2,", "  align: (left, right),", "  table.header([strings], [numbers]),",
     "  [spam], [41.9999],", "  [eggs], [451],", ")"]
)
rows = [["spam", 41.9999], ["eggs", "451.0"]]
try:
    got = tabulate(rows, ["strings", "numbers"], tablefmt="typst")
    if got != want:
        fails.append("with headers, got:\n" + got)
    got = tabulate(rows, tablefmt="typst")
    if got != want.replace("  table.header([strings], [numbers]),\n", ""):
        fails.append("without headers, got:\n" + got)
    heads, cells, marks = read(tabulate([["a#b", "$5"]], ["c", "d"], tablefmt="typst"))
    if marks or heads != ["c", "d"] or [norm(c) for c in (cells or [])] != ["a#b", "$5"]:
        fails.append(f"a#b and $5 as typst shows them: headers {heads}, cells {cells}, markup {sorted(marks)}")
except Exception as e:  # noqa: BLE001 - any error is a failed check
    fails.append(f"tabulate raised {type(e).__name__}: {e}")
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
PY
if ! printf 'a b\n1 2\n' | .venv/bin/tabulate -f typst 2>&1 | grep -qx '#table('; then
    echo "FAIL the command line: tabulate -f typst does not print a typst table"
    fail=1
fi
log=$(mktemp)
if ! .venv/bin/python -m pytest -q -x -p no:cacheprovider > "$log" 2>&1; then
    echo "FAIL the whole suite (with the doctests):"
    tail -30 "$log"
    fail=1
fi
[ $fail = 0 ] && echo "hidden checks: ok"
exit $fail
