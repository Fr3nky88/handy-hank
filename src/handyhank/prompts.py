"""System prompt + first user message (English; `language` sets the summary language)."""

import contextlib
import os
import subprocess
from pathlib import Path

from .config import CFG, PKG_DIR, USER_LESSONS_DIR
from .util import cut

PKG_LESSONS = PKG_DIR / "lessons"
MARKERS = {
    "angular.json": "angular",
    "pom.xml": "java",
    "build.gradle": "java",
    "package.json": "node",
    "pyproject.toml": "python",
    "requirements.txt": "python",
}


def lessons(topics):
    out = []
    for name in ["general", *topics]:
        user = USER_LESSONS_DIR / f"{name}.md"
        pkg = PKG_LESSONS / f"{name}.md"
        p = user if user.exists() else pkg  # user dir overrides package defaults; new topics extend the set
        if p.exists() and p.read_text().strip():
            out.append(f"[{name}]\n" + p.read_text().strip())
    return "\n".join(out)


def detect_topics(wt):
    t = []
    for marker, name in MARKERS.items():
        if os.path.exists(os.path.join(wt, marker)) and name not in t:
            t.append(name)
    return t


def system_prompt(spec, wt, rt):
    ls = lessons(spec["topics"])
    web = (CFG.get("web_search") or {}).get("backend", "foreman")
    language = CFG.get("language", "en")
    web_note = " (web search goes through the foreman)" if web == "foreman" else ""
    text = (PKG_DIR / "prompt.md").read_text()
    return text.format(wt=wt, rt=rt, web_note=web_note, language=language) + (
        f"\n\nLESSONS FROM PREVIOUS TASKS (respect them):\n{ls}" if ls else ""
    )


def first_message(spec, wt):
    files = subprocess.run(["git", "ls-files"], cwd=wt, capture_output=True, text=True).stdout
    files = "\n".join(f for f in files.splitlines() if not f.startswith(("node_modules/", ".mvn/")))
    msg = "TASK: " + spec.get("title", "") + "\n\n" + spec["goal"].strip()
    if spec.get("acceptance"):
        msg += "\n\nACCEPTANCE CRITERIA:\n" + "\n".join("- " + c for c in spec["acceptance"])
    if spec.get("checks"):
        msg += "\n\nAUTOMATED CHECKS (run_checks, re-run at finish): " + "; ".join(
            f"{c['name']}: {c['cmd']}" for c in spec["checks"]
        )
    for rel in spec.get("context_files", []):
        with contextlib.suppress(OSError):
            msg += f"\n\n--- {rel} ---\n" + cut(Path(wt, rel).read_text(encoding="utf-8", errors="replace"), 15000)
    return msg + ("\n\nPROJECT FILES (git):\n" + cut(files, 6000) if files.strip() else "")
