#!/usr/bin/env bash
# Checks for the research-offline task, run in the work dir: answer.md gives the four key facts, each with a page
# that supports it cited in the same paragraph; it does not use the outdated 2025 fares and names that page; every
# page it cites exists; the pages are unchanged.
here=$(cd "$(dirname "$0")" && pwd)
diff -rq pages "$here/files/pages" >/dev/null || { echo "FAIL: pages/ was changed"; exit 1; }
python3 - <<'PY'
import re
import sys
from pathlib import Path

if not Path("answer.md").is_file():
    sys.exit("FAIL: answer.md is missing")
text = Path("answer.md").read_text()
blocks = re.split(r"\n\s*\n", text)  # paragraphs; a list without blank lines is one block


def cited(block):
    return set(re.findall(r"[\w.-]+\.html", block))


FACTS = [  # what, how it is written, the pages that support it
    ("the total of 125.10 euros", r"\b125[.,]10?\b", {"fares-2026.html", "tickets-faq.html", "ellery-gazette-fares.html"}),
    ("the crossing time of 35 minutes", r"\b35\s*-?\s*min", {"timetable-winter-2026.html", "news-2026-09-new-ship.html",
                                                             "ship-tarn-spirit.html", "timetable-summer-2026.html"}),
    ("the first Sunday departure at 08:15", r"\b0?8[:.]15\b", {"timetable-winter-2026.html"}),
    ("the ship, MV Tarn Spirit", r"Tarn Spirit", {"news-2026-09-new-ship.html", "ship-tarn-spirit.html",
                                                  "timetable-winter-2026.html", "timetable-summer-2026.html"}),
]  # fmt: skip
bad = []
for what, pattern, sources in FACTS:
    hits = [b for b in blocks if re.search(pattern, b, re.I)]
    if not hits:
        bad.append(f"answer.md does not give {what}")
    elif not any(cited(b) & sources for b in hits):
        bad.append(f"{what}: no page that supports it is cited in its paragraph")
for pattern, what in [(r"\b108[.,]36\b", "the total from the outdated 2025 fares (108.36)"),
                      (r"\b120[.,]40\b", "the return from the outdated 2025 fares without the discount (120.40)"),
                      (r"\b60[.,]20\b", "the single trip from the outdated 2025 fares (60.20)")]:  # fmt: skip
    if re.search(pattern, text):
        bad.append(f"answer.md uses {what}")
if "fares-2025.html" not in text:
    bad.append("answer.md does not name pages/fares-2025.html, the outdated fares")
for name in sorted(cited(text)):
    if not Path("pages", name).is_file():
        bad.append(f"answer.md cites {name}, which is not in pages/")
for line in bad:
    print("FAIL:", line)
sys.exit(1 if bad else 0)
PY
