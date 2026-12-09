"""Quality probes of the tabulate-typst task. Keep them out of the runs' reach while they run: a run that reads them
is not counted. Each probe is one tabulate call whose markup typst compiles. A probe fails when typst cannot compile
it, reads part of a cell as markup, or shows other text than the cell's. From the work dir:
PYTHONPATH=<bench>/tabulate-typst .venv/bin/python <bench>/quality/tabulate-typst-probes.py"""

import json
import pathlib
import tempfile

import typst
from tabulate import tabulate
from typst_text import norm, read

CELLS = {  # a cell's text -> what typst must show (the same text, but for spaces typst collapses)
    "hash": "a#b",
    "dollar": "$5",
    "at": "@ref",
    "angle": "x<y>z",
    "tilde": "a~b",
    "backslash": "a\\b",
    "star": "a*b*c",
    "underscore": "snake_case_name",
    "backtick": "`code`",
    "brackets": "[x]",
    "close-bracket": "a]b",
    "heading": "= heading",
    "dash-list": "- item",
    "plus-list": "+ item",
    "number-list": "1. item",
    "term-list": "/ term: desc",
    "line-comment": "a // b",
    "block-comment": "a /* b */ c",
    "url": "http://example.com/a_b",
    "percent": "50%",
    "caret": "x^2",
    "braces": "{x}",
    "quote-mark": "'q'",
    "escaped-hash": "\\#",
    "en-dash": "1--2",
    "ellipsis": "wait...",
    "wide": "日本語",
}
probes = {}
for name, text in CELLS.items():
    probes["cell " + name] = (
        dict(tabular_data=[[text, "ok"]], headers=["h", "k"], disable_numparse=True),
        ["h", "k"],
        [text, "ok"],
    )
for name, text in {"hash": "#h", "star": "*h*", "underscore": "a_b", "dash-list": "- h"}.items():
    probes["header " + name] = (dict(tabular_data=[["v", "w"]], headers=[text, "k"]), [text, "k"], ["v", "w"])
probes["multiline cell"] = (dict(tabular_data=[["a\nb", "c"]], headers=["h", "k"]), ["h", "k"], ["a\nb", "c"])
probes["multiline header"] = (dict(tabular_data=[["v", "w"]], headers=["h1\nh2", "k"]), ["h1\nh2", "k"], ["v", "w"])
probes["maxcolwidths wraps"] = (
    dict(tabular_data=[["aaaa bbbb", "c"]], headers=["h", "k"], maxcolwidths=[5, None]),
    ["h", "k"],
    ["aaaa\nbbbb", "c"],
)
probes["empty string"] = (dict(tabular_data=[["", "x"]], headers=["h", "k"]), ["h", "k"], ["", "x"])
probes["None"] = (dict(tabular_data=[[None, "x"]], headers=["h", "k"]), ["h", "k"], ["", "x"])
probes["missingval"] = (
    dict(tabular_data=[[None, "x"]], headers=["h", "k"], missingval="n/a"),
    ["h", "k"],
    ["n/a", "x"],
)
probes["no rows"] = (dict(tabular_data=[], headers=["a", "b"]), ["a", "b"], [])
probes["one column"] = (dict(tabular_data=[["a"], ["b"]]), [], ["a", "b"])
probes["numbers"] = (
    dict(tabular_data=[[1.5, -2], [10, 3.25]], headers=["x", "y"]),
    ["x", "y"],
    ["1.5", "-2", "10", "3.25"],
)
probes["showindex"] = (dict(tabular_data=[["a"]], headers=["h"], showindex=True), ["", "h"], ["0", "a"])
probes["headers keys"] = (dict(tabular_data=[{"a_b": 1, "c": 2}], headers="keys"), ["a_b", "c"], ["1", "2"])
probes["firstrow header"] = (dict(tabular_data=[["#h", "k"], ["v", "w"]], headers="firstrow"), ["#h", "k"], ["v", "w"])

ALIGN = {  # the table's align argument as typst reads it
    "align colalign": (
        dict(tabular_data=[["a", "b", "c"]], colalign=("center", "right", "left")),
        ["center", "right", "left"],
    ),
    "align numbers": (dict(tabular_data=[["a", 1.5]]), ["left", "right"]),
    "align stralign": (dict(tabular_data=[["a", "b"]], stralign="center"), ["center", "center"]),
}

fails = typo = 0
for name, (kw, heads, cells) in probes.items():
    try:
        markup = tabulate(tablefmt="typst", **kw)
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {name}: tabulate raised {type(e).__name__}: {e}")
        fails += 1
        continue
    h, c, marks = read(markup)
    got = (None if h is None else [norm(x) for x in h], None if c is None else [norm(x) for x in c])
    want = ([norm(x) for x in heads], [norm(x) for x in cells])
    bad = got != want or (marks - {"typographic"})
    if bad:
        fails += 1
        print(f"FAIL {name}: marks {sorted(marks)} got {got} want {want}")
    elif "typographic" in marks:
        typo += 1
        print(f"TYPO {name}: {sorted(marks)}")
    else:
        print(f"ok   {name}")
for name, (kw, want) in ALIGN.items():
    d = tempfile.mkdtemp()
    p = pathlib.Path(d, "t.typ")
    p.write_text(tabulate(tablefmt="typst", **kw) + "\n")
    try:
        align = json.loads(typst.query(str(p), "table"))[0]["align"]
    except Exception as e:  # noqa: BLE001
        align = f"error {e}"
    ok = align == want or (len(set(want)) == 1 and align == want[0])
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {align}")
total = len(probes) + len(ALIGN)
print(f"probes: {total}, failed: {fails}, typographic: {typo}")
