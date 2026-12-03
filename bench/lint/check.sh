#!/usr/bin/env bash
# Checks for the lint task, run in the work dir: ruff is clean with the original settings (noqa comments and other
# ruff settings do not count), the tests pass unchanged, and two fixes that the tests do not see are right.
here=$(cd "$(dirname "$0")" && pwd)
cfg=$here/files/pyproject.toml
fail=0
no() { echo "FAIL: $*"; fail=1; }
cmp -s pyproject.toml "$cfg" || no "pyproject.toml was changed"
diff -rq -x __pycache__ tests "$here/files/tests" >/dev/null || no "the tests were changed"
ruff check --ignore-noqa --config "$cfg" --output-format concise --quiet . || no "ruff check finds problems"
ruff format --check --config "$cfg" --quiet . || no "ruff format --check fails"
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
python3 - <<'PY' || fail=1
import tempfile
from pathlib import Path

from shelf.books import Book, load, tagged

bad = 0
books = [Book("Dune", "Frank Herbert", 1965, ["sf"])]
if [len(tagged(books, "sf")) for _ in range(2)] != [1, 1]:
    print("FAIL: tagged() called twice also returns the books of the first call")
    bad = 1
with tempfile.TemporaryDirectory() as d:
    Path(d, "bad.json").write_text("{not json")
    try:
        empty = load(Path(d, "bad.json")).books == []
    except Exception:
        empty = False
if not empty:
    print("FAIL: load() of a file that is not valid JSON does not give an empty catalog")
    bad = 1
raise SystemExit(bad)
PY
exit $fail
