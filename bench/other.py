"""Another coding agent on the bench (issue #20): opencode with the same local model, setup.sh and check.sh as Hank.

opencode runs inside Hank's own sandbox (handyhank.sandbox.build_argv), so its commands see what Hank's see: the
work dir, the toolchains, an empty home; not this repo or the checks. It gets the task as Hank does (title, goal,
the step and the expected outputs), without the checks' commands, Hank's lessons or the file list. A staged spec runs
one step per session, as Hank restarts the conversation between steps.
After each session the step's checks run outside the sandbox (handyhank.tools.run_checks, the text Hank gets). With
--feedback N a failed check goes back to the same session, up to N times per step: Hank's contract around an agent
it does not own. `first_try` says whether every step passed its checks before any feedback, which is opencode alone.
One JSONL row per run goes to bench/results/opencode-<model>-<date>.jsonl. Run it with the Python that has handyhank,
e.g. ~/.local/share/handyhank/runner/.venv/bin/python bench/other.py bugfix --feedback 3"""

import argparse
import json
import re
import shlex
import subprocess
import time
from collections import Counter
from pathlib import Path

import yaml

from handyhank import sandbox
from handyhank.tools import run_checks, task_env

BENCH = Path(__file__).resolve().parent
RESULTS = BENCH / "results"
OTHER = Path.home() / ".local/share/handyhank-other"  # node_modules/ (opencode-ai), opencode.json, cache/
OPENCODE = OTHER / "node_modules/.bin/opencode"
SKIP = 77


def task_message(spec, k, done):
    """Hank's first message without its checks, lessons and file list (handyhank.prompts.first_message)."""
    msg = "TASK: " + spec.get("title", "") + "\n\n" + (spec.get("goal") or "").strip()
    if steps := spec.get("steps"):
        msg += "\n\nDone:\n" + "\n".join("- " + d for d in done) if done else ""
        msg += f"\n\nSTEP {k + 1} of {len(steps)}:\n" + steps[k]["goal"].strip()
        if later := [s["goal"].strip().splitlines()[0] for s in steps[k + 1 :]]:
            msg += "\n\nNext:\n" + "\n".join("- " + n for n in later)
    if outs := spec.get("outputs"):
        msg += "\n\nEXPECTED OUTPUTS:\n" + "\n".join("- " + o for o in outs)
    return msg


def opencode(cell, work, message, session, seconds, model):
    """One `opencode run` in the sandbox: (its JSON events, the session id, whether it timed out)."""
    cmd = [str(OPENCODE), "run", "--format", "json", "--auto", "-m", model, *(["-s", session] if session else [])]
    env = {
        "OPENCODE_CONFIG": str(OTHER / "opencode.json"),
        "XDG_CACHE_HOME": str(OTHER / "cache"),  # LSP servers it downloads, shared by the runs
        **{f"XDG_{d}_HOME": str(cell / d.lower()) for d in ("DATA", "CONFIG", "STATE")},
        **{f"OPENCODE_DISABLE_{f}": "1" for f in ("AUTOUPDATE", "MODELS_FETCH", "CLAUDE_CODE")},
    }
    argv = sandbox.build_argv(
        shlex.join([*cmd, message]) + " < /dev/null",
        str(work),
        str(cell / "tmp"),
        extra_rw=[str(cell), str(OTHER / "cache")],
        env=env,
        extra_ro=[str(OTHER / "node_modules"), str(OTHER / "opencode.json")],
    )
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=seconds, env=task_env(sandbox=True))
        stdout, err, late = out.stdout, out.stderr, False
    except subprocess.TimeoutExpired as e:
        text = [x if isinstance(x, str) else (x or b"").decode(errors="replace") for x in (e.stdout, e.stderr)]
        stdout, err, late = *text, True
    with open(cell / "opencode.log", "a") as f:
        f.write(err)
    events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    return events, next((e["sessionID"] for e in events if e.get("sessionID")), session), late


def run_task(task, work, model, feedback, limit):
    proc = subprocess.run(["bash", str(task / "setup.sh"), str(work)], capture_output=True, text=True)
    if proc.returncode == SKIP:
        print(f"{task.name}: {proc.stdout.strip()}", flush=True)
        return None
    if proc.returncode != 0:
        raise SystemExit(f"{task.name}: setup failed (exit {proc.returncode})\n{proc.stdout}{proc.stderr}")
    spec = yaml.safe_load((task / "spec.yml").read_text().replace("{task}", str(task)))
    cell = work.parent / f"{work.name}.opencode"
    (cell / "tmp").mkdir(parents=True)

    t0, events, done, first_try, rounds, late = time.time(), [], [], True, 0, False
    for k, step in enumerate(spec.get("steps") or [spec]):
        message, session = task_message(spec, k, done), None
        for _ in range(feedback + 1):
            left = limit - (time.time() - t0)
            if left <= 0:
                late = True
                break
            ev, session, late = opencode(cell, work, message, session, left, model)
            events += ev
            ok, text, _ = run_checks(spec, str(work), k)
            if ok or late:
                break
            first_try, rounds = False, rounds + 1
            message = f"The checks failed:\n\n{text}\n\nFix the work so that they pass."
        done.append(step["goal"].strip().splitlines()[0])
        if late:
            break

    check = subprocess.run(["bash", str(task / "check.sh")], cwd=work, capture_output=True, text=True)
    failures = [line for line in (check.stdout + check.stderr).splitlines() if line.startswith("FAIL")]
    ends = [e["part"]["tokens"] for e in events if e["type"] == "step_finish"]
    prompt = sum(t["input"] + t["cache"]["read"] for t in ends)
    gen = sum(t["output"] + t["reasoning"] for t in ends)
    n = max(len(ends), 1)
    return {
        "task": task.name,
        "agent": "opencode " + subprocess.run([OPENCODE, "--version"], capture_output=True, text=True).stdout.strip(),
        "model": model,
        "passed": check.returncode == 0,
        "first_try": first_try and not late,
        "feedback_rounds": rounds,
        "timeout": late,
        "failures": failures,
        "steps": len(ends),
        "tokens": prompt + gen,
        "minutes": round((time.time() - t0) / 60, 1),
        "prompt_per_request": round(prompt / n),
        "generated_per_request": round(gen / n),
        "tools": dict(Counter(e["part"]["tool"] for e in events if e["type"] == "tool_use")),
        "errors": [e.get("error") for e in events if e["type"] == "error"][:5],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tasks", nargs="*", help="task folder names in bench/ (default: every folder with a spec.yml)")
    ap.add_argument("--model", default="lmstudio/inkling-2-mini", help="opencode's provider/model")
    ap.add_argument("--feedback", type=int, default=3, help="failed checks sent back per step (default: 3)")
    ap.add_argument("--limit", type=int, default=1800, help="seconds per task, as Hank's timeout (default: 1800)")
    ap.add_argument("--repeat", type=int, default=1, help="runs of each task (default: 1)")
    args = ap.parse_args()
    if not OPENCODE.exists():
        raise SystemExit(f"needs opencode in {OTHER}: npm install --prefix {OTHER} opencode-ai")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    RESULTS.mkdir(parents=True, exist_ok=True)
    names = args.tasks or sorted(p.name for p in BENCH.iterdir() if (p / "spec.yml").exists())
    for r in range(1, args.repeat + 1):
        for name in names:
            row = run_task(BENCH / name, RESULTS / f"{stamp}-oc-{name}-{r}", args.model, args.feedback, args.limit)
            if row is None:
                continue
            mid = re.sub(r"[^\w.-]+", "-", args.model.split("/", 1)[-1])
            with open(RESULTS / f"opencode-{mid}-{stamp[:8]}.jsonl", "a") as f:
                f.write(json.dumps({"run": r, **row}) + "\n")
            verdict = "pass" if row["passed"] else "FAIL"
            print(f"{name} {r} {verdict} first_try={row['first_try']} rounds={row['feedback_rounds']} "
                  f"steps={row['steps']} minutes={row['minutes']}", flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
