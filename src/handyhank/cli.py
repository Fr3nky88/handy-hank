"""hank — CLI for Handy Hank (argparse).

Subcommands: run, brief, resume, say, verdict, report, status, watch, list, lesson, stats, cost, doctor.
Exit codes: 0 done, 3 paused for the foreman (a question, out of steps, a stall, a server error), 1 failed.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import yaml

from . import __version__
from .agent import INTERRUPTED, Agent, answer_open_calls, answer_pause, new_state
from .config import CFG, RUNS_DIR, USER_LESSONS_DIR
from .doctor import machine_checks, model_checks
from .mcp import serve
from .models import is_local, resolve
from .prompts import detect_topics
from .report import report
from .run import Run
from .secrets import mask
from .secrets import values as secret_values
from .stats import calls_of, card, cost, newest_session, project_logs, read_events, run_stats, table
from .toolkit import tools_of
from .tools import Toolbox, offered

EXIT = {"done": 0, "needs_input": 3}
PYPI = "https://pypi.org/pypi/handyhank/json"


def version_key(v):
    return tuple(int(n) for n in re.findall(r"\d+", v))


def update_notice(cmd):
    """Once a day the first command asks PyPI for Hank's latest version, and says on stderr when it is newer than this
    one. It sends nothing but the request, waits 2 seconds at most and stays quiet offline; HANDYHANK_NO_UPDATE_CHECK
    turns it off. The MCP server, whose stderr nobody reads, does not ask."""
    if cmd == "mcp" or os.environ.get("HANDYHANK_NO_UPDATE_CHECK"):
        return
    stamp = Path(RUNS_DIR).parent / "update-check"
    try:
        if time.time() - stamp.stat().st_mtime < 24 * 3600:
            return
    except OSError:
        pass
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.touch()  # before asking: offline, the next try is tomorrow
        req = urllib.request.Request(PYPI, headers={"User-Agent": f"handyhank/{__version__}"})
        with urllib.request.urlopen(req, timeout=2) as r:
            latest = json.load(r)["info"]["version"]
    except Exception:
        return
    if version_key(latest) > version_key(__version__):
        print(f"hank: {latest} is out (this is {__version__}): pipx upgrade handyhank", file=sys.stderr)


def load_spec(path):
    """The spec, or an exit that says what is wrong with it: a foreman fixes a spec faster from that than from a
    traceback."""
    try:
        spec = yaml.safe_load(Path(path).read_text())
    except OSError as e:
        sys.exit(f"hank: {e}")
    except yaml.YAMLError as e:
        sys.exit(f"hank: {path} is not valid YAML: {e}\nQuote a value that contains ': ', or write it as a block (|).")
    ok = isinstance(spec, dict) and (spec.get("goal") or spec.get("steps"))
    if not ok or not all(isinstance(s, dict) and s.get("goal") for s in spec.get("steps") or []):
        sys.exit(f"hank: {path}: a spec needs a goal, or steps that each have a goal")
    checks = [*(spec.get("checks") or []), *(c for step in spec.get("steps") or [] for c in step.get("checks") or [])]
    if not all(isinstance(c, dict) and c.get("name") and (c.get("cmd") or c.get("judge")) for c in checks):
        sys.exit(f"hank: {path}: each check needs a name and a cmd or a judge, as in {{name: tests, cmd: pytest -q}}")
    fmt = spec.get("format")
    if fmt is not None and not (
        isinstance(fmt, dict)
        and all(isinstance(k, str) and k.startswith(".") for k in fmt)
        and all(v is None or v == "" or (isinstance(v, str) and "{file}" in v) for v in fmt.values())
    ):
        sys.exit(
            f"hank: {path}: format maps a file suffix such as .py to a command with {{file}} in it, "
            "such as ruff format {file}"
        )
    if missing := [n for n in spec.get("secrets") or [] if not os.environ.get(n)]:
        sys.exit(f"hank: {path}: secrets not set in the environment: {', '.join(missing)}")
    return spec


def go_background(run, st):
    """Print the run id, then go on detached from the caller (fork, a new session, stdio on /dev/null)."""
    print(run.id, flush=True)
    if os.fork():
        sys.exit(0)
    os.setsid()
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    guarded(run, st)


def cmd_brief(a):
    """`hank brief QUESTION`: a read-only run that answers with a map of the code the question involves."""
    try:
        model = resolve(CFG, a.model)  # before any setup: a wrong name leaves no run behind
    except ValueError as e:
        sys.exit(f"hank: {e}")
    repo = os.path.abspath(os.path.expanduser(a.repo or os.getcwd()))
    if not os.path.isdir(repo):
        sys.exit(f"hank: {repo} is not a folder")
    rid = time.strftime("%Y%m%d-%H%M%S-") + "brief"
    run = Run(rid)
    topics = detect_topics(repo)
    model_id = re.sub(r"[^\w.-]+", "-", model["model"])
    spec = {
        "title": "brief: " + a.question[:80],
        "goal": a.question,
        "repo": repo,
        "model": a.model,
        "brief": True,
        "topics": [*topics, f"profile-{model['profile']}", f"model-{model_id}"],
    }
    st = new_state(spec, repo, run)
    run.log("== START", rid, "topics", spec["topics"], "directory", repo)
    run.save(st)
    if a.background:
        go_background(run, st)
    guarded(run, st)


def cmd_run(a):
    spec = load_spec(a.spec)
    try:
        model = resolve(CFG, spec.get("model"))  # before any setup: a wrong name leaves no run behind
        judge = spec.get("judge_model") or CFG.get("judge_model")
        for m in [model, resolve(CFG, judge)] if judge else [model]:
            if spec.get("private") and not is_local(m["url"]):  # every model of a private task stays local
                host = urlparse(m["url"]).hostname
                sys.exit(f"hank: a private task needs models on this machine or its network: {m['name']} is at {host}")
        offered(tools_of(Toolbox, Agent), spec)
    except ValueError as e:
        sys.exit(f"hank: {e}")
    rid = time.strftime("%Y%m%d-%H%M%S-") + re.sub(r"[^a-z0-9]+", "-", spec.get("title", "task").lower())[:30].strip(
        "-"
    )
    run = Run(rid)
    run.secrets = secret_values(spec)  # masked in the run's events and log from the first one
    repo = os.path.abspath(os.path.expanduser(spec.get("repo") or run.dir + "/work"))
    if spec.get("worktree"):
        wt = os.path.join(run.dir, "wt")
        branch = spec.get("branch") or "handyhank/" + rid
        argv = ["git", "-C", repo, "worktree", "add", "-q", "-b", branch, wt, spec.get("base", "HEAD")]
        subprocess.run(argv, check=True)
    else:
        wt = repo
        os.makedirs(wt, exist_ok=True)
    topics = spec.get("topics") or detect_topics(wt)
    model_id = re.sub(r"[^\w.-]+", "-", model["model"])  # a flat lesson name, also for ids such as "org/model"
    spec["topics"] = [*topics, f"profile-{model['profile']}", f"model-{model_id}"]  # lessons for this model
    st = new_state(spec, wt, run)
    run.log("== START", rid, "topics", spec["topics"], "directory", wt)
    run.save(st)
    if a.background:
        go_background(run, st)
    guarded(run, st)


def alive(pid):
    """Whether the process that ran a run still exists."""
    try:
        os.kill(pid, 0)
    except (OSError, TypeError):
        return False
    return True


def cmd_resume(a):
    run = existing_run(a.id)
    st = run.load()
    if st["status"] == "running" and not alive(st.get("pid")):  # killed without a pause: kill -9, a closed session
        answer_open_calls(st["messages"], INTERRUPTED)
        st["status"] = "needs_input"
    if st["status"] == "done":  # the foreman's review sends a finished run back to work
        st.update(status="needs_input", question_kind="review")
    if st["status"] != "needs_input":
        sys.exit(f"task {a.id} is not waiting for an answer (status: {st['status']})")
    answer = Path(a.answer_file).read_text() if a.answer_file else (a.answer or "")
    if not answer and not a.answer_file:
        sys.exit("hank resume: provide --answer-file FILE or an answer argument")
    answer_pause(st, answer)
    run.save(st)
    run.log("== RESUME with foreman answer")
    if a.background:
        go_background(run, st)
    guarded(run, st)


def cmd_say(a):
    run = existing_run(a.id)
    st = run.load()
    if st["status"] not in ("running", "needs_input"):
        sys.exit(f"task {a.id} is not running (status: {st['status']})")
    if a.stop:
        open(os.path.join(run.inbox, "stop"), "w").close()
        return
    text = a.text or ""
    ns = time.time_ns()
    tmp = os.path.join(run.inbox, f"{ns}.txt.tmp")
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, os.path.join(run.inbox, f"{ns}.txt"))
    print(f"note queued for {a.id}")


def cmd_verdict(a):
    run = existing_run(a.id)
    st = run.load()
    if st["status"] == "running":
        sys.exit(f"hank verdict: task {a.id} is still running")
    st["verdict"], st["verdict_note"] = a.verdict, a.note
    run.save(st)
    run.event("verdict", verdict=a.verdict, note=a.note)
    print(f"{a.id}: {a.verdict}")


def cmd_report(a):
    run = existing_run(a.id)
    st = run.load()
    print(mask(report(run, st), st.get("secrets")))


def cmd_list(a):
    for d in sorted(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else []:
        try:
            st = json.loads(Path(RUNS_DIR, d, "state.json").read_text())
            print(f"{d}  {st['status']:12} steps={st['step']:3}  {st['spec'].get('title', '')}")
        except (OSError, ValueError):
            pass


def cmd_lesson(a):
    USER_LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    with open(USER_LESSONS_DIR / f"{a.topic}.md", "a") as f:
        f.write("- " + " ".join(a.text).strip() + "\n")
    print("lesson added to", a.topic)


def existing_run(rid):
    if not os.path.isdir(os.path.join(RUNS_DIR, rid)):
        sys.exit(f"hank: no task {rid}")
    return Run(rid)


def event_line(e):
    t = time.strftime("%H:%M:%S", time.localtime(e["t"]))
    if e["kind"] == "step":
        return f"{t} step {e['step']} {e['tool']} {e['secs']}s -> {e['result']}"
    if e["kind"] == "anomaly":
        return f"{t} ANOMALY {e['what']} {e.get('detail', '')}".rstrip()
    if e["kind"] == "budget":
        why = "step finished" if e["before"] is None else f"checks improved {e['before']} -> {e['after']}"
        return f"{t} budget: segment {e['segment']} ({why})"
    if e["kind"] == "step_done":
        return f"{t} STEP {e['step']} of {e['of']} done: {e['summary']}"
    if e["kind"] == "note":
        return f"{t} NOTE {e['text']}"
    if e["kind"] == "judge":
        return f"{t} JUDGE [{e['name']}] {e['verdict']} ({e['model']}, {e['secs']}s)"
    return f"{t} end {e['status']}" + (f" ({e['reason']})" if e.get("reason") else "")


def cmd_status(a):
    run = existing_run(a.id)
    st = run.load()
    tk, steps = st["tokens"], [e for e in read_events(run.dir) if e["kind"] == "step"][-5:]
    n = len(st["spec"].get("steps") or [])
    stage = f"STEP {len(st['steps_done']) + 1} of {n} | " if n else ""
    status = st["status"] if st["status"] != "running" or alive(st.get("pid")) else "interrupted (resume it)"
    out = [
        f"{run.id}  {st['spec'].get('title', '')}",
        f"status: {status} | {stage}segment {st['segment']}, step {st['step']} | model: {st.get('model')}",
        f"{round((time.time() - st['started']) / 60, 1)} min | {tk['prompt']} tokens read, "
        f"{tk['completion']} generated",
    ]
    for title, text in (("Plan", st.get("plan")), ("Question for the foreman", st.get("question"))):
        if text:
            out.append(f"\n## {title}\n{text}")
    out.append("\n## Last steps\n" + ("\n".join(f"{e['tool']} -> {e['result']}" for e in steps) or "(none)"))
    out.append(f"\nnotes waiting: {len(list(Path(run.inbox).glob('*.txt')))}")
    print(mask("\n".join(out), st.get("secrets")))


def cmd_watch(a):
    """Print the events so far, then follow; stop at an end event once the run is no longer running."""
    run, seen = existing_run(a.id), 0
    sec = run.load().get("secrets")
    shown = {"anomaly", "note", "budget", "step_done", "judge", "end"} | ({"step"} if a.steps else set())
    while True:
        events = read_events(run.dir)
        for e in events[seen:]:
            if e["kind"] in shown:
                print(mask(event_line(e), sec), flush=True)
            if e["kind"] == "end" and run.load()["status"] != "running":
                return
        seen = len(events)
        time.sleep(0.5)


def cmd_stats(a):
    for rid in a.ids:
        if not Path(RUNS_DIR, rid, "state.json").exists():
            sys.exit(f"hank: no task {rid}")
    ids = a.ids or sorted(p.parent.name for p in Path(RUNS_DIR).glob("*/state.json"))
    calls = calls_of(a.sessions if a.sessions is not None else project_logs(os.getcwd()))  # read once, for every run
    rows = [run_stats(Path(RUNS_DIR, rid), calls) for rid in ids]
    rows = card(rows) if a.card else rows
    print("\n".join(map(json.dumps, rows)) if a.json else table(rows))


def cmd_cost(a):
    paths = a.paths or newest_session(os.getcwd())
    if not paths:
        sys.exit(f"hank cost: no Claude Code session for {os.getcwd()}")
    total = cost(paths, a.since, a.until)
    print(json.dumps(total) if a.json else table([total]))


def cmd_doctor(a):
    try:
        if a.all:
            names = list(CFG["models"]) if CFG.get("models") else ["default"]
            models = [resolve(CFG, name) for name in names]
            judge = CFG.get("judge_model")
            if judge:
                resolve(CFG, judge)  # an unknown judge exits before any check, as in `hank run`
        else:
            models = [resolve(CFG, a.model)]  # before any check: an unknown name exits as in `hank run`
    except ValueError as e:
        sys.exit(f"hank: {e}")
    failed = False

    def show(check):
        nonlocal failed
        if a.json:
            print(json.dumps(check), flush=True)
        else:
            print(f"{check['status']:<8} {check['name']}: {check['detail']}", flush=True)
            if check["fix"]:
                print(f"        fix: {check['fix']}", flush=True)
        failed = failed or check["status"] == "fail"

    for m in models:
        if a.all and not a.json:
            print(f"== {m['name']} ==", flush=True)
        for check in model_checks(m):
            show(check)
    if a.all and not a.json:
        print("== machine ==", flush=True)
    for check in machine_checks():
        show(check)
    sys.exit(1 if failed else 0)


def finish_and_exit(run, st):
    if st["status"] == "done" and st["spec"].get("commit"):
        subprocess.run(["git", "add", "-A"], cwd=st["wt"])
        subprocess.run(["git", "commit", "-q", "-m", "handyhank: " + st["spec"].get("title", run.id)], cwd=st["wt"])
    run.event("end", status=st["status"], reason=st.get("reason"), cause=st.get("cause"))
    txt = mask(report(run, st), st.get("secrets"))
    Path(run.dir, "report.md").write_text(txt)  # written when the run ends; `hank report` only reads
    print(txt)
    sys.exit(EXIT.get(st["status"], 1))


def guarded(run, st):
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # SIGTERM pauses like Ctrl-C
    st["pid"] = os.getpid()  # a run whose process is gone can be resumed
    run.save(st)
    try:
        Agent(run, st).loop()
    except Exception as e:
        st["status"] = "failed"
        st["reason"] = f"{type(e).__name__}: {e}"
        run.save(st)
    finish_and_exit(run, st)


def main():
    ap = argparse.ArgumentParser(
        prog="hank", description="Handy Hank — a local LLM does the work, the foreman designs and inspects."
    )
    ap.add_argument("--version", action="version", version=f"hank {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="start a task (prints the report at the end)")
    p.add_argument("spec")
    p.add_argument("--background", action="store_true", help="print the run id at once and go on detached")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("brief", help="read the project and answer a question with a map of the code it involves")
    p.add_argument("question")
    p.add_argument("--repo", metavar="DIR", help="the folder to read (default: the current folder)")
    p.add_argument("--model", metavar="NAME", help="the model to use (default: the config's)")
    p.add_argument("--background", action="store_true", help="print the run id at once and go on detached")
    p.set_defaults(func=cmd_brief)
    p = sub.add_parser("resume", help="resume a task paused on a question to the foreman")
    p.add_argument("id")
    p.add_argument("--answer-file", metavar="FILE")
    p.add_argument("answer", nargs="?")
    p.add_argument("--background", action="store_true", help="print the run id at once and go on detached")
    p.set_defaults(func=cmd_resume)
    p = sub.add_parser("say", help="queue a note for a running task (or --stop to stop it)")
    p.add_argument("id")
    p.add_argument("text", nargs="?")
    p.add_argument("--stop", action="store_true")
    p.set_defaults(func=cmd_say)
    p = sub.add_parser(
        "verdict",
        description="Record the foreman's verdict on a run after reviewing it.",
        help="the foreman's verdict on a run after reviewing it (pass: kept as is; fail: had to be fixed or redone)",
    )
    p.add_argument("id", help="the task id")
    p.add_argument(
        "verdict",
        choices=["pass", "fail"],
        help="pass = the work was kept as it is; fail = it had to be fixed or redone",
    )
    p.add_argument("note", nargs="?", default="", help="optional note for the verdict")
    p.set_defaults(func=cmd_verdict)
    p = sub.add_parser("report", help="reprint the report")
    p.add_argument("id")
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("status", help="show a task's state (no model call)")
    p.add_argument("id")
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("watch", help="follow a task's events: anomalies, notes, end (--steps: every step)")
    p.add_argument("id")
    p.add_argument("--steps", action="store_true", help="also print step events")
    p.set_defaults(func=cmd_watch)
    sub.add_parser("list", help="list tasks").set_defaults(func=cmd_list)
    p = sub.add_parser(
        "lesson", help="add a lesson (general, a topic such as python or video, profile-small, model-<model id>)"
    )
    p.add_argument("topic")
    p.add_argument("text", nargs="+")
    p.set_defaults(func=cmd_lesson)
    p = sub.add_parser("stats", help="numbers per run: steps, tokens, model time, tools (all runs or the ids)")
    p.add_argument("ids", nargs="*")
    p.add_argument("--json", action="store_true", help="one JSON line per row")
    p.add_argument("--card", action="store_true", help="the report card: one row per model")
    p.add_argument(
        "--sessions",
        metavar="PATH",
        nargs="*",
        default=None,
        help="session logs to read the review's tokens from (default: this folder's Claude Code project)",
    )
    p.set_defaults(func=cmd_stats)
    p = sub.add_parser("cost", help="the foreman's tokens from its session logs (default: the newest here)")
    p.add_argument("paths", nargs="*")
    p.add_argument("--since", default="", help="ISO time in UTC, e.g. 2026-12-03T05:00")
    p.add_argument("--until", default="", help="ISO time in UTC (excluded)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_cost)
    p = sub.add_parser(
        "doctor", help="check the setup: probe the model live, then the machine; suggests fixes, never edits the config"
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument("--model", metavar="NAME")
    group.add_argument("--all", action="store_true", help="every configured model, then the machine")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)
    sub.add_parser("mcp", help="an MCP server on stdio over these commands, for agents that call tools").set_defaults(
        func=lambda a: serve()
    )
    a = ap.parse_args()
    update_notice(a.cmd)
    a.func(a)


if __name__ == "__main__":
    main()
