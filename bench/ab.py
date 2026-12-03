"""The paid half of the benchmark: one Claude Code session per task and arm, inside a sandbox, scored by check.sh.

Arms: `alone` (the foreman does the work), `hank` (it delegates to Hank), `haiku` (it delegates to a Haiku
subagent). Each session runs in bubblewrap with an empty home: it sees its own work dir and the tools it needs,
not this repo, the checks, earlier results, Claude Code's transcripts or the model server's logs. check.sh runs after
the session, outside the sandbox. One JSONL row per session goes to bench/results/ab-<stamp>.jsonl.
The login is a copy of the access token without the refresh token, so a session cannot renew or change it."""

import argparse
import json
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

import yaml

BENCH = Path(__file__).resolve().parent
HOME = Path.home()
AB = HOME / ".local/share/handyhank-ab"  # venv/ (hank), bin/ (ruff), hank-config.yml, cells/
MARKERS = ("check.sh", "handy-hank", ".claude", ".lmstudio", "handyhank/runs", "git log --all", "reflog")
HANK_GUIDE = """Hank, your local worker: a coding agent that runs a small model on this machine (free to run, slower and
less able than you). To use it:
1. Write a spec in YAML outside the work folder, e.g. /tmp/spec.yml:
   title: a short name
   repo: <the absolute path of the work folder>
   goal: |
     What to do, precisely: the files, the expected result, what must not change, how to run the tests.
   checks:  # commands that must pass (exit code 0) before Hank may finish
     - name: tests
       cmd: python3 -m unittest -q
2. `hank run /tmp/spec.yml` works until Hank finishes or pauses, usually 1 to 15 minutes, and prints its report.
   Give the Bash call a timeout of 600000 ms; if the run is still going, `hank watch <id>` waits for it.
3. If it pauses with a question: `hank resume <id> "your answer or instructions"`.
"""
FOREMAN = "You are the foreman: have {who} do the work, then review the result (git diff) and fix what is wrong."
ARMS = {
    "alone": ("Do the work yourself.", ["Agent"]),
    "hank": (HANK_GUIDE + FOREMAN.format(who="Hank"), ["Agent"]),
    "haiku": (FOREMAN.format(who='a subagent (the Agent tool with model "haiku")'), []),
}


def sandbox(cell, cmd):
    """The command inside bubblewrap: read-only system, empty home, writable cell, a clean environment."""
    ro = [HOME / ".local/share/claude", HOME / ".local/bin", AB / "venv", AB / "bin", AB / "hank-config.yml"]
    env = {
        "HOME": str(HOME),
        "PATH": f"{AB}/venv/bin:{AB}/bin:{HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "HANDYHANK_RUNS": str(cell / "runs"),
        "HANDYHANK_CONFIG": str(AB / "hank-config.yml"),
        "CLAUDE_CONFIG_DIR": str(cell / "config"),
    }
    args = ["bwrap", "--die-with-parent", "--clearenv", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    args += ["--tmpfs", "/tmp", "--tmpfs", str(HOME)]
    for p in ro:
        args += ["--ro-bind", str(p), str(p)]
    args += ["--bind", str(cell), str(cell), "--chdir", str(cell / "work")]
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


def run_cell(task, arm, cell, model, budget):
    """Set up the task, run the session in the sandbox, score it with check.sh, and return its row."""
    work = cell / "work"
    (cell / "config").mkdir(parents=True)
    (cell / "runs").mkdir()
    subprocess.run(["bash", str(BENCH / task / "setup.sh"), str(work)], check=True, capture_output=True)
    goal = yaml.safe_load((BENCH / task / "spec.yml").read_text())["goal"]
    text, deny = ARMS[arm]
    prompt = f"Task, in the current folder {work}:\n{goal}\n{text}\nWhen you are done, end with a short summary."
    cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose"]
    cmd += ["--permission-mode", "bypassPermissions", "--max-budget-usd", str(budget), "--strict-mcp-config"]
    cmd += ["--disallowedTools", "WebSearch", "WebFetch", *deny]
    creds, t0, timeout = login(cell), time.time(), False
    try:
        with open(cell / "transcript.jsonl", "w") as out:
            subprocess.run(sandbox(cell, cmd), stdout=out, stderr=subprocess.STDOUT, timeout=5400)
    except subprocess.TimeoutExpired:
        timeout = True
    finally:
        creds.unlink()
    events = [json.loads(x) for x in (cell / "transcript.jsonl").read_text().splitlines() if x.startswith("{")]
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    check = subprocess.run(["bash", str(BENCH / task / "check.sh")], cwd=work, capture_output=True, text=True)
    own = Counter(  # the foreman's own tool calls, not its subagents'
        b["name"]
        for e in events
        if e.get("type") == "assistant" and not e.get("parent_tool_use_id")
        for b in e["message"]["content"]
        if b.get("type") == "tool_use"
    )
    hank = [json.loads(s.read_text())["tokens"] for s in (cell / "runs").glob("*/state.json")]
    return {
        "task": task,
        "arm": arm,
        "passed": check.returncode == 0,
        "failures": [x for x in (check.stdout + check.stderr).splitlines() if x.startswith("FAIL")],
        "cost_usd": result.get("total_cost_usd"),
        "minutes": round((time.time() - t0) / 60, 1),
        "turns": result.get("num_turns"),
        "subtype": "timeout" if timeout else result.get("subtype"),
        "is_error": result.get("is_error", True),
        "models": result.get("modelUsage"),
        "foreman_tools": dict(own),
        "foreman_edits": sum(own[k] for k in ("Edit", "Write", "MultiEdit", "NotebookEdit")),
        "hank_runs": len(hank),
        "hank_tokens": hank,
        "suspicious": audit(cell),
        "cell": str(cell),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tasks", nargs="+", help="task folder names in bench/")
    ap.add_argument("--arms", nargs="+", default=list(ARMS), choices=list(ARMS))
    ap.add_argument("--model", default="claude-opus-5-5", help="the foreman's model")
    ap.add_argument("--budget", type=float, default=3.0, help="the cap of one session, in dollars")
    ap.add_argument("--total", type=float, default=20.0, help="stop starting sessions once this much is spent")
    args = ap.parse_args()
    if not (AB / "venv/bin/hank").exists() or not shutil.which("bwrap"):
        raise SystemExit(f"needs bwrap, and hank installed in {AB}/venv")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = BENCH / "results" / f"ab-{stamp}.jsonl"
    out.parent.mkdir(exist_ok=True)
    spent = 0.0
    for task in args.tasks:
        for arm in args.arms:
            if spent >= args.total:
                raise SystemExit(f"stopped: {spent:.2f} $ spent, the total cap is {args.total} $")
            row = run_cell(task, arm, AB / "cells" / f"{stamp}-{task}-{arm}", args.model, args.budget)
            spent += row["cost_usd"] or 0
            with open(out, "a") as f:
                f.write(json.dumps(row) + "\n")
            print(
                f"{task} {arm}: {'pass' if row['passed'] else 'FAIL'} {row['cost_usd']} $ {row['minutes']} min "
                f"edits={row['foreman_edits']} hank_runs={row['hank_runs']} suspicious={row['suspicious']}",
                flush=True,
            )
            if row["is_error"] and row["subtype"] != "error_max_budget_usd":
                raise SystemExit(f"stopped: the session failed ({row['subtype']}); see {row['cell']}")


if __name__ == "__main__":
    main()
