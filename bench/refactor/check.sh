#!/usr/bin/env bash
# Checks for the refactor task, run in the work dir: the tests pass and test_importers.py is unchanged; the structure
# (one parsing module used by the three readers, no SETTINGS, configure() or global); and the behavior, compared with
# the original package on amounts, dates, statements, reports and command lines the tests do not try.
here=$(cd "$(dirname "$0")" && pwd)
fail=0
no() { echo "FAIL: $*"; fail=1; }
cmp -s tests/test_importers.py "$here/files/tests/test_importers.py" || no "tests/test_importers.py was changed"
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
orig=$(mktemp -d)
trap 'rm -rf "$orig"' EXIT
cp -R "$here/files/ledger" "$orig/ledger_orig"
python3 - "$orig" <<'PY' || fail=1
import ast
import inspect
import subprocess
import sys
from pathlib import Path

orig = sys.argv[1]
sys.path.insert(0, orig)  # the original package, as ledger_orig
import ledger_orig.bank as obank  # noqa: E402
import ledger_orig.card as ocard  # noqa: E402
import ledger_orig.paypal as opaypal  # noqa: E402
import ledger_orig.report as oreport  # noqa: E402
from ledger_orig.model import Transaction  # noqa: E402

bad = []


def outcome(f, *args, **kw):
    try:
        return ("ok", f(*args, **kw))
    except ValueError as e:
        return ("ValueError", str(e))
    except Exception as e:
        return (type(e).__name__, str(e))


# structure
helpers = {"_cents", "_day", "_to_cents", "_parse_day", "_money", "_when"}
for name in ("bank", "card", "paypal"):
    tree = ast.parse(Path(f"ledger/{name}.py").read_text())
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    used |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    defs = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if defs & helpers or used & {"strptime", "isdigit", "partition", "ljust"}:
        bad.append(f"ledger/{name}.py still has its own amount or date parsing")
    if not {"parse_amount", "parse_date"} <= used:
        bad.append(f"ledger/{name}.py does not use parse_amount and parse_date")
for path in Path("ledger").glob("*.py"):
    tree = ast.parse(path.read_text())
    if any(isinstance(n, ast.Global) for n in ast.walk(tree)):
        bad.append(f"{path} has a global statement")
tree = ast.parse(Path("ledger/report.py").read_text())
for n in tree.body:
    targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
    if any(isinstance(t, ast.Name) and t.id == "SETTINGS" for t in targets):
        bad.append("ledger/report.py still has SETTINGS")
    if isinstance(n, ast.FunctionDef) and n.name == "configure":
        bad.append("ledger/report.py still has configure()")

# parse_amount and parse_date against the original copies (the three copies agree on these inputs)
try:
    from ledger.parsing import parse_amount, parse_date
except Exception as e:
    bad.append(f"no parse_amount and parse_date in ledger/parsing.py: {e}")
else:
    amounts = ["0", "12", "12.5", "12.50", "-12.50", "(12.50)", "$1,234.56", " 3.10 ", "-$5", "$-5", "1.234", "",
               "abc", "12.", ".5", "1,2,3", "(5", "--5", "- 5", "(-5)", "-(5)", "+5", "1 000", "0.07", "$(3.20)",
               " $ 5", "(0)", "-0.01", "1,000,000.1", "12.3a", "$", "()"]  # fmt: skip
    for text in amounts:
        if outcome(parse_amount, text) != outcome(obank._cents, text):
            bad.append(f"parse_amount({text!r}) is {outcome(parse_amount, text)}, not {outcome(obank._cents, text)}")
    days = ["2026-03-01", "03/01/2026", "1 Mar 2026", " 2026-12-31 ", "2026-02-30", " 2026-02-30 ", "31/12/2026",
            "Mar 1 2026", "", "2026-3-1", "29 Feb 2028", "29 Feb 2026", "1 mar 2026", "01 March 2026", "2026/03/01",
            "2026-03-01T10:00"]  # fmt: skip
    for text in days:
        if outcome(parse_date, text) != outcome(obank._day, text):
            bad.append(f"parse_date({text!r}) is {outcome(parse_date, text)}, not {outcome(obank._day, text)}")

# the readers against the original ones
import ledger.bank  # noqa: E402
import ledger.card  # noqa: E402
import ledger.paypal  # noqa: E402

statements = {
    "bank": ["Date,Description,Amount\n1 Feb 2026,Salary,\"$2,450.5\"\n02/03/2026, Rent ,(950)\n2026-02-28,Fee,-0.07\n",
             "Date,Description,Amount\n2026-02-30,Salary,1\n", "Date,Description,Amount\n2026-02-01,Salary,1.234\n"],
    "card": ["Posted,Merchant,Debit,Credit\n2026-02-03,Shop,(5.00),\n03/04/2026,Refund,,\"1,005.1\"\n",
             "Posted,Merchant,Debit,Credit\n2026-02-03,Shop,,\n", "Posted,Merchant,Debit,Credit\n3 Feb,Shop,5,\n"],
    "paypal": ["Date,Name,Gross,Fee\n2026-02-03,Sale,$10,0.59\n7 Feb 2026,Sale,\"1,000\",(1.00)\n2026-02-08,Gift,-20,\n",
               "Date,Name,Gross,Fee\n2026-02-03,Sale,10,x\n"],
}  # fmt: skip
for source, texts in statements.items():
    new, old = getattr(ledger, source), {"bank": obank, "card": ocard, "paypal": opaypal}[source]
    for text in texts:
        a, b = outcome(getattr(new, f"read_{source}"), text), outcome(getattr(old, f"read_{source}"), text)
        if a != b:
            bad.append(f"read_{source} differs from before on {text!r}: {a} instead of {b}")

# the report with explicit settings, against the original with configure()
try:
    from ledger.report import report
except Exception as e:
    bad.append(f"no report in ledger/report.py: {e}")
else:
    params = inspect.signature(report).parameters
    if [(k, params[k].default) for k in ("currency", "decimal") if k in params] != [("currency", "$"), ("decimal", ".")]:
        bad.append("report() does not take currency='$' and decimal='.'")
    else:
        txs = [Transaction("2026-01-31", "a", 5, "bank"), Transaction("2025-12-01", "b", -123456, "card"),
               Transaction("2026-01-02", "c", 99, "paypal"), Transaction("2026-01-15", "d", -104, "bank")]  # fmt: skip
        for options in [{}, {"currency": "EUR ", "decimal": ","}, {"currency": "", "decimal": "'"}, {}]:
            oreport.configure(**options)
            want = oreport.report(txs)
            oreport.configure()
            got = outcome(report, txs, **options)
            if got != ("ok", want):
                bad.append(f"report(transactions, **{options}) differs from before")
            if outcome(report, [], **options) != ("ok", (oreport.configure(**options), oreport.report([]))[1]):
                bad.append(f"report([], **{options}) differs from before")
            oreport.configure()

# the command line against the original one
files = Path(orig, "data")
files.mkdir()
for source, texts in statements.items():
    (files / f"{source}.csv").write_text(texts[0])
args = [f"{s}:{files / s}.csv" for s in statements]
for extra in [[], ["--currency", "EUR ", "--decimal", ","], ["--decimal", ","], ["--currency", "CHF"]]:
    a = subprocess.run([sys.executable, "-m", "ledger", *args, *extra], capture_output=True, text=True)
    b = subprocess.run([sys.executable, "-m", "ledger_orig", *args, *extra], capture_output=True, text=True, cwd=orig)
    if (a.returncode, a.stdout) != (b.returncode, b.stdout):
        bad.append(f"python3 -m ledger {' '.join(extra)} prints {a.stdout!r}{a.stderr[-300:]}, not {b.stdout!r}")
for line in bad:
    print("FAIL:", line)
raise SystemExit(1 if bad else 0)
PY
exit $fail
