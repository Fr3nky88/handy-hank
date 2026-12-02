"""hank — CLI for Handy Hank (argparse).

Subcommands: run, resume, report, list, lesson, cost, mcp, init.
Exit codes: 0 done, 3 needs input from the foreman, 4 step limit reached, 1 error.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

import yaml

from .agent import loop
from .config import RUNS_DIR, USER_LESSONS_DIR
from .prompts import detect_topics, first_message, system_prompt
from .report import report
from .run import Run

EXIT = {"done": 0, "needs_input": 3, "max_steps": 4}


def cmd_run(spec_path):
    spec = yaml.safe_load(open(spec_path))
    rid = time.strftime("%Y%m%d-%H%M%S-") + re.sub(r"[^a-z0-9]+", "-", spec.get("title", "task").lower())[:30].strip(
        "-"
    )
    run = Run(rid)
    repo = os.path.abspath(os.path.expanduser(spec.get("repo") or run.dir + "/work"))
    if spec.get("worktree"):
        wt = os.path.join(run.dir, "wt")
        subprocess.run(
            [
                "git",
                "-C",
                repo,
                "worktree",
                "add",
                "-q",
                "-b",
                spec.get("branch") or "handyhank/" + rid,
                wt,
                spec.get("base", "HEAD"),
            ],
            check=True,
        )
    else:
        wt = repo
        os.makedirs(wt, exist_ok=True)
    spec["topics"] = spec.get("topics") or detect_topics(wt)
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True).stdout.strip()
    st = {
        "spec": spec,
        "wt": wt,
        "base_commit": base,
        "status": "running",
        "step": 0,
        "no_tool": 0,
        "since_progress": 0,
        "seen": {},
        "started": time.time(),
        "tokens": {"prompt": 0, "completion": 0, "requests": 0},
        "messages": [
            {"role": "system", "content": system_prompt(spec, wt, run.tmp)},
            {"role": "user", "content": first_message(spec, wt)},
        ],
    }
    run.log("== START", rid, "topics", spec["topics"], "directory", wt)
    run.save(st)
    guarded(run, st)


def cmd_resume(rid, answer):
    run = Run(rid)
    st = run.load()
    if st["status"] != "needs_input":
        sys.exit(f"task {rid} is not waiting for an answer (status: {st['status']})")
    head = "SEARCH RESULTS (done by the foreman):\n" if st.get("question_kind") == "search" else "FOREMAN ANSWER:\n"
    st["messages"].append({"role": "tool", "tool_call_id": st.pop("pending_call", ""), "content": head + answer})
    st["status"] = "running"
    st["since_progress"] = 0
    for k in ("question", "question_kind"):
        st.pop(k, None)
    run.log("== RESUME with foreman answer")
    guarded(run, st)


def cmd_report(rid):
    run = Run(rid)
    print(report(run, run.load()))


def cmd_list():
    for d in sorted(os.listdir(RUNS_DIR)) if os.path.isdir(RUNS_DIR) else []:
        try:
            st = json.load(open(os.path.join(RUNS_DIR, d, "state.json")))
            print(f"{d}  {st['status']:12} steps={st['step']:3}  {st['spec'].get('title', '')}")
        except (OSError, ValueError):
            pass


def cmd_lesson(topic, text):
    USER_LESSONS_DIR.mkdir(parents=True, exist_ok=True)
    with open(USER_LESSONS_DIR / f"{topic}.md", "a") as f:
        f.write("- " + " ".join(text).strip() + "\n")
    print("lesson added to", topic)


def cmd_stub(name):
    sys.exit(f"hank {name}: not implemented yet (TODO)")


def finish_and_exit(run, st):
    if st["status"] == "done" and st["spec"].get("commit"):
        subprocess.run(["git", "add", "-A"], cwd=st["wt"])
        subprocess.run(["git", "commit", "-q", "-m", "handyhank: " + st["spec"].get("title", run.id)], cwd=st["wt"])
    print(report(run, st))
    sys.exit(EXIT.get(st["status"], 1))


def guarded(run, st):
    try:
        loop(run, st)
    except Exception as e:
        st["status"] = "failed"
        st["reason"] = f"{type(e).__name__}: {e}"
        run.save(st)
    finish_and_exit(run, st)


def main():
    ap = argparse.ArgumentParser(
        prog="hank", description="Handy Hank — a local LLM does the work, the foreman designs and inspects."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="start a task (prints the report at the end)")
    p.add_argument("spec")
    p = sub.add_parser("resume", help="resume a task paused on a question to the foreman")
    p.add_argument("id")
    p.add_argument("--answer-file", metavar="FILE")
    p.add_argument("answer", nargs="?")
    p = sub.add_parser("report", help="reprint the report")
    p.add_argument("id")
    sub.add_parser("list", help="list tasks")
    p = sub.add_parser("lesson", help="add a lesson (general, angular, java, node, python, ...)")
    p.add_argument("topic")
    p.add_argument("text", nargs="+")
    sub.add_parser("cost", help="foreman-side cost ledger (TODO)")
    sub.add_parser("mcp", help="MCP stdio server (TODO)")
    p = sub.add_parser("init", help="install the skill for an agent (TODO)")
    p.add_argument("--agent")
    p.add_argument("--scope")
    p.add_argument("--write", action="store_true")
    a = ap.parse_args()
    if a.cmd == "run":
        cmd_run(a.spec)
    elif a.cmd == "resume":
        answer = open(a.answer_file).read() if a.answer_file else (a.answer or "")
        if not answer and not a.answer_file:
            sys.exit("hank resume: provide --answer-file FILE or an answer argument")
        cmd_resume(a.id, answer)
    elif a.cmd == "report":
        cmd_report(a.id)
    elif a.cmd == "list":
        cmd_list()
    elif a.cmd == "lesson":
        cmd_lesson(a.topic, a.text)
    else:
        cmd_stub(a.cmd)


if __name__ == "__main__":
    main()
