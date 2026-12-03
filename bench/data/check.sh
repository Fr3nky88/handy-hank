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
from collections import Counter, defaultdict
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


def size_and_top_share(png):
    """Width, height and the share of the most common pixel of an 8-bit, non-interlaced PNG (share None if the PNG
    is of another kind, which this check does not decode)."""
    chunks, i = {}, 8
    while i < len(png):
        n, kind = struct.unpack(">I4s", png[i : i + 8])
        chunks[kind] = chunks.get(kind, b"") + png[i + 8 : i + 8 + n]
        i += 12 + n
    w, h, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"][:13])
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    if depth != 8 or interlace or bpp is None:
        return w, h, None
    raw, stride, prev, count = zlib.decompress(chunks[b"IDAT"]), w * bpp, bytearray(w * bpp), Counter()
    for y in range(h):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        for x in range(stride) if kind else ():  # undo the row's filter (PNG spec, section 9)
            a, b, c = line[x - bpp] if x >= bpp else 0, prev[x], prev[x - bpp] if x >= bpp else 0
            p = a + b - c
            pred = {1: a, 2: b, 3: (a + b) // 2}.get(kind)
            if pred is None:
                pred = a if abs(p - a) <= abs(p - b) and abs(p - a) <= abs(p - c) else b if abs(p - b) <= abs(p - c) else c
            line[x] = (line[x] + pred) & 255
        count.update(bytes(line[x : x + bpp]) for x in range(0, stride, bpp))
        prev = line
    return w, h, count.most_common(1)[0][1] / (w * h)


png = Path("chart.png").read_bytes() if Path("chart.png").exists() else b""
w, h, top = size_and_top_share(png) if png[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0, None)
if w < 800 or h < 500:
    bad.append("chart.png is not a PNG of at least 800x500 pixels")
elif top is not None and top > 0.99:  # one colour fills the image: nothing is drawn
    bad.append("chart.png looks blank")
print("\n".join("FAIL: " + b for b in bad))
raise SystemExit(1 if bad else 0)
PY
exit $fail
