#!/usr/bin/env bash
# Checks for the data task, run in the work dir: the revenue per month, the total and the best month in summary.md,
# computed here from the original orders.csv (never printed), and chart.png a PNG that is big enough and not blank.
here=$(cd "$(dirname "$0")" && pwd)
fail=0
cmp -s orders.csv "$here/files/orders.csv" || { echo "FAIL: orders.csv was changed"; fail=1; }
python3 - "$here/files/orders.csv" <<'PY' || fail=1
import csv
import re
import struct
import sys
import zlib
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))
want = defaultdict(Decimal)
for r in rows:
    if r["status"] != "cancelled":
        want[r["date"][:7]] += int(r["quantity"]) * Decimal(r["unit_price"])
bad = []
text = Path("summary.md").read_text().replace("*", "") if Path("summary.md").exists() else ""
cells = {k.lower(): v for k, v in re.findall(r"^\|\s*(\d{4}-\d{2}|total)\s*\|\s*([^|]*?)\s*\|\s*$", text, re.M | re.I)}
months = re.findall(r"^\|\s*(\d{4}-\d{2})\s*\|", text, re.M)
if months != sorted(want):
    bad.append("the table's months are not the months of the data, once each, in calendar order")
bad += [f"the revenue of {m} is wrong" for m in sorted(want) if m in cells and cells[m] != f"{want[m]:.2f}"]
if cells.get("total") != f"{sum(want.values()):.2f}":
    bad.append("the total row is wrong or missing")
best = re.search(r"Best month:\s*(\d{4}-\d{2})", text)
if not best or best.group(1) != max(want, key=want.get):
    bad.append("the best month is wrong or missing")
png = Path("chart.png").read_bytes() if Path("chart.png").exists() else b""
w, h = struct.unpack(">II", png[16:24]) if png[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)
if w < 800 or h < 500:
    bad.append("chart.png is not a PNG of at least 800x500 pixels")
else:
    data, i = b"", 8
    while i < len(png):
        n, kind = struct.unpack(">I4s", png[i : i + 8])
        data += png[i + 8 : i + 8 + n] if kind == b"IDAT" else b""
        i += 12 + n
    if len(set(zlib.decompress(data))) < 8:
        bad.append("chart.png looks blank")
print("\n".join("FAIL: " + b for b in bad))
raise SystemExit(1 if bad else 0)
PY
exit $fail
