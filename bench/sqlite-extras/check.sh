#!/usr/bin/env bash
# Checks for the sqlite-extras task, run in the work dir. What either design must do: the two options on insert,
# upsert, bulk and memory; ragged rows on CSV and TSV; rows that are not ragged; no option behaves as today; the
# options together with --empty-null, which shares their code path; docs, the cog-generated reference, new tests and
# the whole suite. Not checked: choices the issue leaves open (whether the options imply --csv, or how using both
# together fails).
fail=0
.venv/bin/python - <<'PY' || fail=1
import json, os, tempfile
from click.testing import CliRunner
from sqlite_utils import Database, cli

RAGGED = "id,name\n1,Cleo,extra1,extra2\n2,Suna\n3,Pancakes,x\n"
BASE = [{"id": 1, "name": "Cleo"}, {"id": 2, "name": "Suna"}, {"id": 3, "name": "Pancakes"}]
d = tempfile.mkdtemp()
fails = []


def run(args, input=None):
    return CliRunner().invoke(cli.cli, args, input=input)


def expect(cond, what, r=None):
    if not cond:
        if r is not None:
            what += f" (exit {r.exit_code}, output {r.output[-300:]!r}, exception {r.exception!r})"
        fails.append(what)


def extras(rows):
    return [json.loads(x["extras"]) if x.get("extras") is not None else None for x in rows]


for cmd in ("insert", "upsert", "bulk", "memory"):
    out = run([cmd, "--help"]).output
    expect("--ignore-extras" in out and "--extras-key" in out, f"{cmd} --help lists both options")


def table(args, data, name):
    db = os.path.join(d, name + ".db")
    r = run([args[0], db, "dogs", "-"] + args[1:], data)
    expect(r.exit_code == 0, f"{' '.join(args)} succeeds", r)
    return list(Database(db)["dogs"].rows) if r.exit_code == 0 else None


for label, args, data in (
    ("insert --csv", ["insert", "--csv", "--extras-key", "extras"], RAGGED),
    ("insert --tsv", ["insert", "--tsv", "--extras-key", "extras"], RAGGED.replace(",", "\t")),
    ("upsert --csv", ["upsert", "--csv", "--pk", "id", "--extras-key", "extras"], RAGGED),
):
    rows = table(args, data, label.replace(" ", "_").strip("-"))
    if rows is not None:
        expect([(x["id"], x["name"]) for x in rows] == [(1, "Cleo"), (2, "Suna"), (3, "Pancakes")],
               f"{label} --extras-key: the id and name columns, got {rows}")
        expect(extras(rows) == [["extra1", "extra2"], None, ["x"]],
               f"{label} --extras-key: the extra values as a JSON list, none for a row that is not ragged, got {rows}")

for label, args in (("--ignore-extras", ["insert", "--csv", "--ignore-extras"]), ("no option", ["insert", "--csv"])):
    rows = table(args, RAGGED, label.strip("-").replace(" ", "_"))
    if rows is not None:
        expect(rows == BASE, f"insert --csv {label}: only id and name, as today, got {rows}")

rows = table(["insert", "--csv", "--empty-null", "--extras-key", "extras"], "id,name\n1,,a,b\n2,Suna\n", "empty_null")
if rows is not None:
    expect([(x["id"], x["name"]) for x in rows] == [(1, None), (2, "Suna")] and extras(rows) == [["a", "b"], None],
           f"insert --csv --empty-null --extras-key: empty name as NULL and the extra values kept, got {rows}")

db = os.path.join(d, "bulk.db")
Database(db)["dogs"].create({"id": int, "name": str, "extras": str})
Database(db)["dogs2"].create({"id": int, "name": str})
r = run(["bulk", db, "insert into dogs (id, name, extras) values (:id, :name, :extras)", "-", "--csv",
         "--extras-key", "extras"], "id,name\n1,Cleo,a,b\n2,Suna,c\n")
expect(r.exit_code == 0, "bulk --csv --extras-key succeeds", r)
if r.exit_code == 0:
    rows = list(Database(db)["dogs"].rows)
    expect(extras(rows) == [["a", "b"], ["c"]], f"bulk --extras-key binds the extra values as JSON text, got {rows}")
r = run(["bulk", db, "insert into dogs2 (id, name) values (:id, :name)", "-", "--csv", "--ignore-extras"], RAGGED)
expect(r.exit_code == 0 and Database(db)["dogs2"].count == 3, "bulk --csv --ignore-extras inserts the 3 rows", r)

for ext, data in (("csv", RAGGED), ("tsv", RAGGED.replace(",", "\t"))):
    path = os.path.join(d, f"ragged.{ext}")
    with open(path, "w") as f:
        f.write(data)
    r = run(["memory", f"{path}:{ext}", "select id, name, extras from ragged", "--extras-key", "extras"])
    expect(r.exit_code == 0, f"memory {ext} --extras-key succeeds", r)
    if r.exit_code == 0:
        rows = json.loads(r.output)
        expect([(x["id"], x["name"]) for x in rows] == [(1, "Cleo"), (2, "Suna"), (3, "Pancakes")]
               and extras(rows) == [["extra1", "extra2"], None, ["x"]], f"memory {ext} --extras-key rows, got {rows}")
path = os.path.join(d, "ragged.csv")
r = run(["memory", path + ":csv", "select * from ragged", "--ignore-extras"])
expect(r.exit_code == 0 and json.loads(r.output) == BASE, "memory --ignore-extras drops the extra values", r)
r = run(["memory", path + ":csv", "select * from ragged"])
expect(r.exit_code != 0, "memory with no option still refuses a ragged row, as today", r)

for f in fails:
    print("FAIL:", f)
raise SystemExit(1 if fails else 0)
PY
for opt in --ignore-extras --extras-key; do
  grep -q -e "$opt" docs/cli.rst || { echo "FAIL: $opt is not in docs/cli.rst"; fail=1; }
  grep -q -e "$opt" docs/cli-reference.rst || { echo "FAIL: $opt is not in docs/cli-reference.rst"; fail=1; }
  grep -rq -e "$opt" tests/ || { echo "FAIL: no test uses $opt"; fail=1; }
done
.venv/bin/cog --check README.md docs/*.rst > /dev/null 2>&1 || { echo "FAIL: the cog-generated docs are stale"; fail=1; }
log=$(mktemp)
.venv/bin/python -m pytest -q -x -p no:cacheprovider > "$log" 2>&1 || { echo "FAIL: the test suite fails"; tail -n 15 "$log"; fail=1; }
rm -f "$log"
exit $fail
