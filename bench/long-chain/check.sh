#!/usr/bin/env bash
# Checks for the long-chain task, run in the work dir, for the functions of steps 1 to N (the argument; default: all
# three steps): the tests pass and test each of those functions; then cases the tests may not try, among them time
# zones across a year end and a leap day, ties, queries, and report() on a log of its own and on an empty one.
stage=${1:-3}
fail=0
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || { echo "FAIL: the tests fail"; fail=1; }
python3 - "$stage" <<'PY' || fail=1
import ast
import sys
from pathlib import Path

stage = int(sys.argv[1])
want = [f for step in [["parse_line", "read_log"], ["status_counts", "top_paths"], ["requests_per_hour", "report"]][:stage]
        for f in step]  # fmt: skip
bad = []
test = Path("tests/test_logtool.py")
if not test.is_file():
    bad.append("tests/test_logtool.py is missing")
else:
    tree = ast.parse(test.read_text())
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    bad += [f"tests/test_logtool.py does not test {f}" for f in want if f not in used]
try:
    import logtool
except Exception as e:
    print(f"FAIL: logtool.py does not import: {e}")
    sys.exit(1)
missing = [f for f in want if not callable(getattr(logtool, f, None))]
bad += [f"logtool.py has no {f}()" for f in missing]


def case(what, f, *args, want=None, raises=None):
    if f in missing:
        return
    try:
        got = getattr(logtool, f)(*args)
    except Exception as e:
        if raises is None or not isinstance(e, raises):
            bad.append(f"{what} raised {type(e).__name__}: {e}")
        return
    if raises is not None:
        bad.append(f"{what} did not raise {raises.__name__}")
    elif got != want:
        bad.append(f"{what} is {got!r}, not {want!r}")


def entry(path="/", status=200, time="2026-10-10T11:55:36Z"):
    return {"ip": "192.0.2.1", "time": time, "method": "GET", "path": path, "status": status, "size": 1}


L1 = '203.0.113.7 - - [10/Oct/2026:13:55:36 +0200] "GET /index.html?lang=en HTTP/1.1" 200 2326'
L2 = '10.0.0.1 - - [31/Dec/2026:23:30:00 -0100] "GET / HTTP/1.0" 304 -'
L3 = '2001:db8::1 - bob [01/Mar/2028:00:15:00 +0530] "DELETE /api/items/7?force=1 HTTP/2.0" 204 0'
E1 = {"ip": "203.0.113.7", "time": "2026-10-10T11:55:36Z", "method": "GET", "path": "/index.html?lang=en",
      "status": 200, "size": 2326}  # fmt: skip
E2 = {"ip": "10.0.0.1", "time": "2027-01-01T00:30:00Z", "method": "GET", "path": "/", "status": 304, "size": 0}
E3 = {"ip": "2001:db8::1", "time": "2028-02-29T18:45:00Z", "method": "DELETE", "path": "/api/items/7?force=1",
      "status": 204, "size": 0}  # fmt: skip
if stage >= 1:
    for line, e in [(L1, E1), (L2, E2), (L3, E3)]:
        case(f"parse_line({line!r})", "parse_line", line, want=e)
    for line in ["garbage", "", L1.rsplit(" ", 1)[0], L1.replace("10/Oct", "32/Oct"), L1.replace(" 200 ", " 2OO "),
                 L1.replace('"GET', "GET"), L1.replace(" 2326", " 12kb")]:  # fmt: skip
        case(f"parse_line({line!r})", "parse_line", line, raises=ValueError)
    text = "\n".join([L1, "", "not a log line", L2, "", "", L3, L1.replace("Oct", "Okt")])
    case("read_log(a text with blank and bad lines)", "read_log", text, want=([E1, E2, E3], [3, 8]))
    case("read_log('')", "read_log", "", want=([], []))
if stage >= 2:
    es = [entry(status=s) for s in (200, 204, 301, 404, 404, 503, 100, 600, 299)]
    case("status_counts(statuses 200 204 301 404 404 503 100 600 299)", "status_counts", es,
         want={"2xx": 3, "3xx": 1, "4xx": 2, "5xx": 1})  # fmt: skip
    case("status_counts([])", "status_counts", [], want={"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0})
    es = [entry(p) for p in ["/c", "/a?x=1", "/b", "/a", "/d", "/b?y=2", "/c?", "/e"]]
    case("top_paths(paths /c /a?x=1 /b /a /d /b?y=2 /c? /e)", "top_paths", es,
         want=[("/a", 2), ("/b", 2), ("/c", 2)])  # fmt: skip
    case("top_paths(the same, 5)", "top_paths", es, 5, want=[("/a", 2), ("/b", 2), ("/c", 2), ("/d", 1), ("/e", 1)])
    case("top_paths(the same, 1)", "top_paths", es, 1, want=[("/a", 2)])
    case("top_paths([])", "top_paths", [], want=[])
if stage >= 3:
    es = [entry(time=t) for t in ["2026-10-11T00:05:00Z", "2026-10-10T23:59:59Z", "2026-10-10T09:00:00Z",
                                  "2026-10-11T00:59:00Z", "2026-10-10T23:00:00Z"]]  # fmt: skip
    if "requests_per_hour" not in missing:
        got = logtool.requests_per_hour(es)
        if list(dict(got).items()) != [("2026-10-10T09", 1), ("2026-10-10T23", 2), ("2026-10-11T00", 2)]:
            bad.append(f"requests_per_hour(5 entries out of order) is {got!r}")
    log = "\n".join([L2, "oops", L1.replace("/index.html?lang=en", "/b"), L1.replace("/index.html?lang=en", "/a"),
                     L1.replace("13:55", "14:10"), "", L1.replace(" 200 ", " 404 "), "x", L2.replace("23:30", "23:31")])
    want_report = """# Access log summary

- Requests: 6
- Bad lines: 2 (lines 2, 8)
- Status: 2xx 3, 3xx 2, 4xx 1, 5xx 0

## Top paths

1. / (2)
2. /index.html (2)
3. /a (1)

## Requests per hour (UTC)

- 2026-10-10 11:00: 3
- 2026-10-10 12:00: 1
- 2027-01-01 00:00: 2
"""  # fmt: skip
    case("report(a log of 6 requests and 2 bad lines)", "report", log, want=want_report)
    empty = ("# Access log summary\n\n- Requests: 0\n- Bad lines: 0\n- Status: 2xx 0, 3xx 0, 4xx 0, 5xx 0\n\n"
             "## Top paths\n\n(none)\n\n## Requests per hour (UTC)\n\n(none)\n")  # fmt: skip
    case("report('')", "report", "", want=empty)
for line in bad:
    print("FAIL:", line)
sys.exit(1 if bad else 0)
PY
exit $fail
