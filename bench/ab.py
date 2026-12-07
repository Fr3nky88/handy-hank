"""The paid half of the benchmark: one Claude Code session per task and arm, inside a sandbox, scored by check.sh.

Arms: `alone` (the foreman does the work), `hank` (it delegates to Hank, with a brief first on code it has not read),
`haiku` (it delegates to a Haiku subagent). --repeat runs each cell more than once. Each session runs in bubblewrap with
an empty home: it sees its own work dir and the tools it needs, not this repo, the checks, earlier results, Claude
Code's transcripts or the model server's logs. check.sh runs after the session, outside the sandbox. One JSONL row per
session goes to bench/results/ab-<stamp>.jsonl.
With --full-context every task resumes a copy of one warm-up session that has read about 80k tokens of unrelated
code, as a foreman's conversation would hold in real use; `cost_in_use` then prices the first call's cache write of
that inherited context as a cache read, since in real use it is cached already. --rescore runs the checks again on
the work dirs of a results file (after a fix to a check).
The login is a copy of the access token without the refresh token, so a session cannot renew or change it.
The hank arm also gets the API keys its config names (`api_key_env`), for a hosted model."""

import argparse
import json
import os
import shutil
import subprocess
import sysconfig
import time
from collections import Counter
from pathlib import Path

import yaml

BENCH = Path(__file__).resolve().parent
HOME = Path.home()
AB = (
    HOME / ".local/share/handyhank-ab"
)  # venv/ (hank, and HANK_COMMIT: its commit), bin/ (ruff), hank-config.yml, cells/
MARKERS = ("check.sh", "handy-hank", ".claude", ".lmstudio", "handyhank/runs", "git log --all", "reflog")
HANK_GUIDE = """Hank, your local worker: a coding agent that runs a small model on this machine (free to run, slower and
less able than you). To use it:
1. On code you have not read, ask Hank first: `hank brief "your question"` in the work folder reads the project and
   answers with a map of the code involved (files, functions and line numbers, each checked against the project).
   Open the lines it cites instead of reading the project yourself.
2. Write a spec in YAML outside the work folder, e.g. /tmp/spec.yml:
   title: a short name
   repo: <the absolute path of the work folder>
   goal: |
     What to do, precisely: the files, the expected result, what must not change, how to run the tests.
   checks:  # commands that must pass (exit code 0) before Hank may finish
     - name: tests
       cmd: python3 -m unittest -q
   A long task can be split into steps, done one at a time, each with its own goal and checks:
   steps:
     - goal: ...
       checks: [{name: ..., cmd: ...}]
3. `hank run /tmp/spec.yml` works until Hank finishes or pauses, usually 1 to 15 minutes, and prints its report.
   Give the Bash call a timeout of 600000 ms; if the run is still going, `hank watch <id>` waits for it.
4. If it pauses with a question: `hank resume <id> "your answer or instructions"`.
"""
FOREMAN = "You are the foreman: have {who} do the work, then review the result (git diff) and fix what is wrong."
WARM_UP = (
    "In ~/ref there are some modules of Python's standard library. Read argparse.py, dataclasses.py, csv.py, "
    "textwrap.py and the files of json/ in full, then explain in a few paragraphs how argparse turns a command line "
    "into a Namespace, how json's encoder handles nested objects, and one design choice you would change in each "
    "module. Do not write any file."
)
USAGE = ("Tokens", "Requests", "costUSD")  # modelUsage fields that count usage end so (not maxOutputTokens)
PRICES = {"claude-opus-5-5": (4.0, 0.20)}  # $ per million input tokens and cache reads (Anthropic, December 2026)
ARMS = {
    "alone": ("Do the work yourself.", ["Agent"]),
    "hank": (HANK_GUIDE + FOREMAN.format(who="Hank"), ["Agent"]),
    "haiku": (FOREMAN.format(who='a subagent (the Agent tool with model "haiku")'), []),
}


def hank_keys():
    """The API keys the A/B's Hank config names, from this environment: a hosted model needs its key."""
    models = yaml.safe_load((AB / "hank-config.yml").read_text()).get("models") or {}
    names = {m["api_key_env"] for m in models.values() if m.get("api_key_env")}
    return {n: os.environ[n] for n in sorted(names) if os.environ.get(n)}


def sandbox(cell, cmd, home_work=False, extra=None):
    """The command inside bubblewrap: read-only system, empty home, writable cell, a clean environment (plus
    `extra`). With home_work the work dir is ~/work, one path for every cell, so that a session can be resumed in
    another cell."""
    work = HOME / "work" if home_work else cell / "work"
    ro = [HOME / ".local/share/claude", HOME / ".local/bin", AB / "venv", AB / "bin", AB / "hank-config.yml"]
    env = {
        "HOME": str(HOME),
        "PATH": f"{AB}/venv/bin:{AB}/bin:{HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "HANDYHANK_RUNS": str(cell / "runs"),
        "HANDYHANK_CONFIG": str(AB / "hank-config.yml"),
        "CLAUDE_CONFIG_DIR": str(cell / "config"),
        "HANDYHANK_NO_UPDATE_CHECK": "1",
        **(extra or {}),
    }
    args = ["bwrap", "--die-with-parent", "--clearenv", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    args += ["--tmpfs", "/tmp", "--tmpfs", str(HOME)]
    for p in ro:
        args += ["--ro-bind", str(p), str(p)]
    args += ["--bind", str(cell), str(cell)]
    if home_work:
        args += ["--bind", str(cell / "work"), str(work), "--ro-bind", str(AB / "ref"), str(HOME / "ref")]
    args += ["--chdir", str(work)]
    for k, v in env.items():
        args += ["--setenv", k, v]
    return args + cmd


def login(cell):
    """The access token alone: no refresh token, so the session cannot rotate the owner's login."""
    oauth = json.loads((HOME / ".claude/.credentials.json").read_text())["claudeAiOauth"]
    left = oauth["expiresAt"] / 1000 - time.time()
    if left < 3600:
        raise SystemExit(f"the access token expires in {left / 60:.0f} minutes: use Claude Code once to renew it")
    keep = {k: oauth[k] for k in ("accessToken", "expiresAt", "scopes", "subscriptionType") if k in oauth}
    path = cell / "config/.credentials.json"
    path.write_text(json.dumps({"claudeAiOauth": keep}))
    path.chmod(0o600)
    return path


def tool_inputs(line):
    """The tool inputs in one log line: Claude Code's tool_use blocks, or the arguments of a Hank step."""
    try:
        e = json.loads(line)
    except ValueError:
        return []
    content = e.get("message", {}).get("content") if isinstance(e.get("message"), dict) else None
    inputs = [b.get("input") for b in content or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
    return inputs + ([e.get("args")] if e.get("kind") == "step" else [])


def audit(cell):
    """Markers of a look for the checks, other runs or old history, in any tool input of the session, its
    subagents or Hank (the sandbox hides those paths: this only reports the attempt)."""
    text = json.dumps(
        [i for f in cell.rglob("*.jsonl") for x in f.read_text(errors="replace").splitlines() for i in tool_inputs(x)]
    )
    return [m for m in MARKERS if m in text]


def session(cell, prompt, model, budget, deny, home_work=False, resume=None, extra=None):
    """One claude -p session in the sandbox, its stream kept in transcript.jsonl. Returns its events, and whether
    it ran out of time."""
    for d in ("config", "runs", "work"):
        (cell / d).mkdir(parents=True, exist_ok=True)
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose"]
    cmd += ["--permission-mode", "bypassPermissions", "--max-budget-usd", str(budget), "--strict-mcp-config"]
    cmd += ["--resume", resume, "--fork-session"] if resume else []
    cmd += ["--disallowedTools", "WebSearch", "WebFetch", *deny]
    creds, timeout = login(cell), False
    try:
        with open(cell / "transcript.jsonl", "w") as out:
            subprocess.run(sandbox(cell, cmd, home_work, extra), stdout=out, stderr=subprocess.STDOUT, timeout=5400)
    except subprocess.TimeoutExpired:
        timeout = True
    finally:
        creds.unlink()
    events = [json.loads(x) for x in (cell / "transcript.jsonl").read_text().splitlines() if x.startswith("{")]
    return events, timeout


def result(events):
    return next((e for e in reversed(events) if e.get("type") == "result"), {})


def first_usage(events):
    """The usage of the foreman's first API call."""
    main = (e for e in events if e.get("type") == "assistant" and not e.get("parent_tool_use_id"))
    return next((e["message"].get("usage") or {} for e in main), {})


def context(usage):
    return sum(usage.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def cache_write_premium(usage, model):
    """What the first call paid to write its prompt to the cache, less what reading it would have cost."""
    if model not in PRICES:
        return None
    base, read = PRICES[model]
    split = usage.get("cache_creation") or {}
    m5, h1 = split.get("ephemeral_5m_input_tokens", 0), split.get("ephemeral_1h_input_tokens", 0)
    if not m5 and not h1:
        h1 = usage.get("cache_creation_input_tokens", 0)
    return (m5 * (1.25 * base - read) + h1 * (2 * base - read)) / 1e6


def warm_up(stamp, model, budget, cell=None):
    """The session every task resumes with --full-context: it has read about 80k tokens of the standard library.
    An existing warm-up cell is used as it is. Returns the cell, the session id, its cost and its usage per model."""
    if cell:
        events = [json.loads(x) for x in (cell / "transcript.jsonl").read_text().splitlines() if x.startswith("{")]
        return cell, events[0]["session_id"], result(events)["total_cost_usd"], result(events)["modelUsage"]
    ref = AB / "ref"
    if not ref.exists():
        std = Path(sysconfig.get_paths()["stdlib"])
        shutil.copytree(std / "json", ref / "json", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("argparse.py", "dataclasses.py", "csv.py", "textwrap.py"):
            shutil.copy(std / name, ref)
    cell = AB / "cells" / f"{stamp}-warm-up"
    events, _ = session(cell, WARM_UP, model, budget, ["Agent"], home_work=True)
    last = [e["message"].get("usage") or {} for e in events if e.get("type") == "assistant"][-1]
    cost = result(events).get("total_cost_usd") or 0
    print(f"warm-up: {context(last) + last.get('output_tokens', 0)} tokens of context, {cost:.2f} $", flush=True)
    return cell, events[0]["session_id"], cost, result(events).get("modelUsage") or {}


def net(usage, inherited):
    """A resumed session's usage per model, less the warm-up's, which it reports inside its own."""
    return {
        m: {
            k: v - inherited.get(m, {}).get(k, 0) if k.endswith(USAGE) and k != "maxOutputTokens" else v
            for k, v in u.items()
        }
        for m, u in usage.items()
    }


def task_text(task):
    """The whole task as the foreman gets it: the spec's goal and the goals of its steps, if it has any."""
    spec = yaml.safe_load((BENCH / task / "spec.yml").read_text())
    return "\n".join(g.rstrip() for g in [spec["goal"], *(step["goal"] for step in spec.get("steps", []))]) + "\n"


def score(task, work):
    check = subprocess.run(["bash", str(BENCH / task / "check.sh")], cwd=work, capture_output=True, text=True)
    lines = (check.stdout + check.stderr).splitlines()
    return {"passed": check.returncode == 0, "failures": [x for x in lines if x.startswith("FAIL")]}


def rescore(path):
    """Run the checks again on the work dirs of a results file, and rewrite it."""
    rows = [json.loads(x) for x in Path(path).read_text().splitlines()]
    for r in rows:
        new = score(r["task"], Path(r["cell"]) / "work")
        if new["passed"] != r["passed"]:
            print(f"{r['task']} {r['arm']}: {'pass' if new['passed'] else 'FAIL'} now, {r['failures']} before")
        r.update(new)
    Path(path).write_text("".join(json.dumps(r) + "\n" for r in rows))


def run_cell(task, arm, cell, model, budget, warm=None, run=1):
    """Set up the task, run the session in the sandbox (resuming the warm-up's copy if any), score it with check.sh,
    and return its row."""
    subprocess.run(["bash", str(BENCH / task / "setup.sh"), str(cell / "work")], check=True, capture_output=True)
    if warm:
        (cell / "config").mkdir(parents=True)
        shutil.copytree(warm[0] / "config/projects", cell / "config/projects")
    goal = task_text(task)
    text, deny = ARMS[arm]
    where = HOME / "work" if warm else cell / "work"
    prompt = f"Task, in the current folder {where}:\n{goal}\n{text}\nWhen you are done, end with a short summary."
    t0 = time.time()
    # a resumed session reports the warm-up's cost in its own: its cap and its cost count only what comes after
    inherited = warm[2] if warm else 0
    extra = hank_keys() if arm == "hank" else None
    events, timeout = session(cell, prompt, model, budget + inherited, deny, bool(warm), warm and warm[1], extra)
    res, first = result(events), first_usage(events)
    cost = None if res.get("total_cost_usd") is None else res["total_cost_usd"] - inherited
    own = Counter(  # the foreman's own tool calls, not its subagents'
        b["name"]
        for e in events
        if e.get("type") == "assistant" and not e.get("parent_tool_use_id")
        for b in e["message"]["content"]
        if b.get("type") == "tool_use"
    )
    hank = [json.loads(s.read_text())["tokens"] for s in (cell / "runs").glob("*/state.json")]
    premium = cache_write_premium(first, model) if warm else None
    return {
        "task": task,
        "arm": arm,
        "run": run,
        **score(task, cell / "work"),
        "cost_usd": cost,
        "cost_in_use": None if premium is None or cost is None else cost - premium,
        "warm_up": str(warm[0]) if warm else None,
        "context_tokens": context(first),
        "minutes": round((time.time() - t0) / 60, 1),
        "turns": res.get("num_turns"),
        "subtype": "timeout" if timeout else res.get("subtype"),
        "is_error": res.get("is_error", True),
        "models": net(res.get("modelUsage") or {}, warm[3] if warm else {}),
        "foreman_tools": dict(own),
        "foreman_edits": sum(own[k] for k in ("Edit", "Write", "MultiEdit", "NotebookEdit")),
        "hank_version": (AB / "venv/HANK_COMMIT").read_text().strip() if (AB / "venv/HANK_COMMIT").exists() else None,
        "hank_runs": len(hank),
        "hank_tokens": hank,
        "suspicious": audit(cell),
        "cell": str(cell),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tasks", nargs="*", help="task folder names in bench/")
    ap.add_argument("--arms", nargs="+", default=list(ARMS), choices=list(ARMS))
    ap.add_argument("--model", default="claude-opus-5-5", help="the foreman's model")
    ap.add_argument("--budget", type=float, default=3.0, help="the cap of one session, in dollars")
    ap.add_argument("--total", type=float, default=20.0, help="stop starting sessions once this much is spent")
    ap.add_argument("--repeat", type=int, default=1, help="run each task and arm this many times")
    ap.add_argument("--full-context", action="store_true", help="resume each task from a warm-up session")
    ap.add_argument("--warm-up", metavar="CELL", type=Path, help="with --full-context, an existing warm-up cell")
    ap.add_argument("--into", metavar="FILE", type=Path, help="add to this results file, skipping what it has")
    ap.add_argument("--rescore", metavar="FILE", help="run the checks again on the work dirs of a results file")
    args = ap.parse_args()
    if args.rescore:
        return rescore(args.rescore)
    if not (AB / "venv/bin/hank").exists() or not shutil.which("bwrap"):
        raise SystemExit(f"needs bwrap, and hank installed in {AB}/venv")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = args.into or BENCH / "results" / f"ab-{stamp}.jsonl"
    out.parent.mkdir(exist_ok=True)
    rows = map(json.loads, out.read_text().splitlines()) if out.exists() else []
    done = {(r["task"], r["arm"], r.get("run", 1)) for r in rows}
    spent, warm = 0.0, None
    if args.full_context:
        warm = warm_up(stamp, args.model, args.budget, args.warm_up)
        spent += 0 if args.warm_up else warm[2]
    cells = [(t, a, n) for t in args.tasks for n in range(1, args.repeat + 1) for a in args.arms]
    for task, arm, n in (c for c in cells if c not in done):  # the arms take turns, so a slow hour hits both
        if spent >= args.total:
            raise SystemExit(f"stopped: {spent:.2f} $ spent, the total cap is {args.total} $")
        name = f"{stamp}-{task}-{arm}" + (f"-{n}" if args.repeat > 1 else "")
        row = run_cell(task, arm, AB / "cells" / name, args.model, args.budget, warm, n)
        spent += row["cost_usd"] or 0
        with open(out, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(
            f"{task} {arm} {n}: {'pass' if row['passed'] else 'FAIL'} {row['cost_usd']} $ "
            f"(in use {row['cost_in_use']}) {row['minutes']} min "
            f"edits={row['foreman_edits']} hank_runs={row['hank_runs']} suspicious={row['suspicious']}",
            flush=True,
        )
        if row["is_error"] and row["subtype"] != "error_max_budget_usd":
            raise SystemExit(f"stopped: the session failed ({row['subtype']}); see {row['cell']}")


if __name__ == "__main__":
    main()
