"""Compile tabulate's typst markup and read back each cell as typst shows it: (header texts, data texts, marks),
where marks names what typst read as markup (strong, emph, list items, headings, raw...) or "compile error: ...".
Typographic substitutions (curly quotes, dashes, ellipsis) are marked "typographic"."""

import json
import pathlib
import tempfile

import typst

TYPO = {"\u2212": "-", "\u2013": "--", "\u2014": "---", "\u2026": "..."}  # what typst made of the text


def flat(node, marks):
    f = node.get("func")
    if f == "text":
        if "\u2212" in node["text"]:  # a hyphen before a digit shows as a minus sign
            marks.add("typographic")
        return node["text"].replace("\u2212", "-")
    if f == "space":
        return " "
    if f == "linebreak":
        return "\n"
    if f == "symbol":
        if node["text"] in TYPO:
            marks.add("typographic")
        return TYPO.get(node["text"], node["text"])
    if f == "smartquote":
        marks.add("typographic")
        return '"' if node.get("double") else "'"
    if f == "sequence":
        return "".join(flat(c, marks) for c in node.get("children", []))
    if f == "link":  # an address typst links by itself: its text is unchanged
        return flat(node["body"], marks)
    marks.add(f)
    return flat(node["body"], marks) if isinstance(node.get("body"), dict) else ""


def read(markup):
    d = tempfile.mkdtemp()
    p = pathlib.Path(d, "t.typ")
    p.write_text(markup + "\n")
    try:
        tables = json.loads(typst.query(str(p), "table"))
    except Exception as e:  # noqa: BLE001 - typst raises its own error types
        return None, None, {"compile error: " + str(e).splitlines()[0][:100]}
    if len(tables) != 1:
        return None, None, {f"{len(tables)} tables"}
    marks, heads, cells = set(), [], []
    for child in tables[0]["children"]:
        if child["func"] == "header":
            heads += [flat(c["body"], marks) for c in child["children"]]
        else:
            cells.append(flat(child["body"], marks))
    return heads, cells, marks


def norm(text):
    """Typst collapses spaces and drops them at the ends of a cell; a line break stays."""
    return "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()
