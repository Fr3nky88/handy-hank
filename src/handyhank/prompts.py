"""System prompt + first user message (English; `language` sets the summary language)."""

import contextlib
import os
import subprocess
import sys
from itertools import islice
from pathlib import Path

from .config import CFG, PKG_DIR, USER_LESSONS_DIR
from .tools import folder_files, no_network, step_checks
from .util import cut

PKG_LESSONS = PKG_DIR / "lessons"
TERMINAL = {
    True: "Temporary files: {tmp}.\nThe terminal runs in a sandbox: you can read the system and the toolchains, not "
    "the user's home; you write only in the project, in the temporary files and in package caches; no credentials.",
    False: "Temporary files: {rt}.\nThe terminal is not sandboxed: it runs with the user's permissions, so change only "
    "what the task needs.",
}
MARKERS = {  # a marker file and its topic; every code project also gets the software lesson
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "go.mod": "go",
    "Cargo.toml": "rust",
    "package.json": "web",
    "pom.xml": "software",
    "build.gradle": "software",
}


def lesson(name):
    """A lesson's text ("" if none); the user's lessons dir overrides the package defaults."""
    user, pkg = USER_LESSONS_DIR / f"{name}.md", PKG_LESSONS / f"{name}.md"
    p = user if user.exists() else pkg
    return p.read_text().strip() if p.exists() else ""


def lessons(topics):
    """Topic and model lessons for the system prompt (the profile's working method goes into the task message)."""
    names = ["general", *(t for t in topics if not t.startswith("profile-"))]
    return "\n".join(f"[{n}]\n{text}" for n in names if (text := lesson(n)))


def detect_topics(wt):
    """Topics from the project's marker files; a code project also gets the software lesson."""
    found = [name for marker, name in MARKERS.items() if os.path.exists(os.path.join(wt, marker))]
    return list(dict.fromkeys(["software", *found])) if found else []


def system_prompt(spec, wt, rt):
    ls = lessons(spec["topics"])
    web = (CFG.get("web_search") or {}).get("backend", "foreman")
    language = CFG.get("language", "en")
    web_note = "; web search goes through the foreman" if web == "foreman" else ""
    text = (PKG_DIR / "prompt.md").read_text()
    tmp = f"/tmp (inside the terminal) = {rt}" if sys.platform == "linux" else f"$TMPDIR (inside the terminal) = {rt}"
    terminal = TERMINAL[bool(CFG.get("sandbox", True))].format(rt=rt, tmp=tmp)
    return text.format(wt=wt, terminal=terminal, web_note=web_note, language=language) + (
        f"\n\nLESSONS FROM PREVIOUS TASKS (respect them):\n{ls}" if ls else ""
    )


BRIEF_PROMPT = """You are a reader, not a worker: the foreman asks you a question about a project and you answer with a
map of the code it involves. You only read: you have read_file and grep, and you close with answer(map). You change
no file and run no command.
Project directory: {wt} (relative paths are relative to this).
How to work:
- Read the question, then find the files and functions involved: start from the project's file list, search with
grep, read only the parts you need with read_file.
- Answer with a map: short lines, each citing path:line or path:start-end, then the function or class name in
backticks, then what it does or why it matters; then what calls what; then what a change would touch; then what you
could not find.
- Every citation is checked against the project before the map is accepted: the file must exist, the lines must be
within it, and a name in backticks right after a citation must be found within the cited lines (a few lines of slack
either side). Cite only what you have read.
- Close with answer(map) when the map is complete. Write it in {language}."""


def brief_system_prompt(wt, language="en"):
    """The system prompt of a brief: reading only, answering with a map (no lessons, no terminal)."""
    return BRIEF_PROMPT.format(wt=wt, language=language)


def project_files(wt):
    """The project's file list and its source ("git" or "folder"), for the first message of a run or a brief."""
    r = subprocess.run(["git", "ls-files"], cwd=wt, capture_output=True, text=True)
    files, source = (r.stdout, "git") if r.returncode == 0 else ("\n".join(islice(folder_files(wt), 1000)), "folder")
    files = "\n".join(f for f in files.splitlines() if not f.startswith(("node_modules/", ".mvn/")))
    return files, source


def brief_first_message(spec, wt):
    """The first message of a brief: the question, then the project's file list."""
    msg = "QUESTION: " + (spec.get("goal") or "").strip()
    files, source = project_files(wt)
    return msg + (f"\n\nPROJECT FILES ({source}):\n" + cut(files, 6000) if files.strip() else "")


def bullets(title, items):
    """A titled list, one item per line ("" without items)."""
    return f"\n\n{title}:\n" + "\n".join("- " + i for i in items) if items else ""


def first_message(spec, wt, done=()):
    files, source = project_files(wt)
    msg = "TASK: " + spec.get("title", "") + "\n\n" + (spec.get("goal") or "").strip()
    steps, k = spec.get("steps") or [], len(done)
    if steps:  # one step at a time: the finished ones by their summaries, the later ones by their first line
        later = [s["goal"].strip().splitlines()[0] for s in steps[k + 1 :]]
        msg += bullets("Done", done) + f"\n\nSTEP {k + 1} of {len(steps)} (call finish when it is done):\n"
        msg += steps[k]["goal"].strip() + bullets("Next", later)
    if no_network(spec):  # the task has no network: say so in one line
        msg += "\n\nNo network: this task has no internet access; web tools are not available."
    msg += bullets("ACCEPTANCE CRITERIA", spec.get("acceptance"))
    msg += bullets("EXPECTED OUTPUTS (finish checks that each one exists and is not empty)", spec.get("outputs"))
    if checks := step_checks(spec, k):
        msg += "\n\nAUTOMATED CHECKS (run_checks, re-run at finish): " + "; ".join(
            f"{c['name']}: {c.get('cmd') or 'judge: ' + c['judge']}" for c in checks
        )
    for rel in spec.get("context_files", []):
        with contextlib.suppress(OSError):
            msg += f"\n\n--- {rel} ---\n" + cut(Path(wt, rel).read_text(encoding="utf-8", errors="replace"), 15000)
    method = "\n".join(text for t in spec.get("topics", []) if t.startswith("profile-") and (text := lesson(t)))
    msg += f"\n\nHOW TO WORK:\n{method}" if method else ""  # followed better here than in the system prompt
    return msg + (f"\n\nPROJECT FILES ({source}):\n" + cut(files, 6000) if files.strip() else "")
