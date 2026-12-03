"""Report rendering (markdown)."""

import subprocess
import time
from pathlib import Path

from .tools import output_sizes


def report(run, st):
    wt = st["wt"]

    def git(*c):
        return subprocess.run(["git", *c], cwd=wt, capture_output=True, text=True).stdout

    stat = git("diff", "--stat", st.get("base_commit", "HEAD")) if st.get("base_commit") else ""
    untracked = git("ls-files", "--others", "--exclude-standard")
    tk = st["tokens"]
    steps_line = (
        f"steps: {st['step']} | segment {st['segment']} | minutes: {round((time.time() - st['started']) / 60, 1)}"
    )
    if n := len(st["spec"].get("steps") or []):
        steps_line += f" | STEP {len(st['steps_done']) + 1} of {n}"
    if st.get("model"):
        steps_line += f" | model: {st['model']}"
    steps_line += f" | local model: {tk['requests']} requests, {tk['prompt']} tokens read, {tk['completion']} generated"
    lines = [
        f"# handyhank {run.id}: {st['spec'].get('title', '')}",
        f"status: {st['status']}" + (f" ({st.get('reason')})" if st.get("reason") else ""),
        steps_line,
        f"directory: {wt}",
    ]
    if st.get("summary"):
        lines += ["", "## Model summary", st["summary"].strip()]
    if st.get("checks"):
        lines += ["", "## Checks", st["checks"]]
    if outputs := output_sizes(st["spec"], wt):
        lines += ["", "## Outputs"]
        lines += [f"- {p} (missing)" if n is None else f"- {p} ({n} bytes)" for p, n in outputs.items()]
    lines += ["", "## Changed files", stat.strip() or "(no tracked changes)"]
    if untracked.strip():
        lines.append("new files: " + ", ".join(untracked.split()[:30]))
    if st["status"] == "needs_input":
        kind = {
            "question": "QUESTION FOR THE FOREMAN",
            "search": "WEB SEARCH REQUESTED (by the foreman)",
            "stop": "STOPPED BY THE FOREMAN",
            "error": "MODEL SERVER ERROR",
            "interrupted": "INTERRUPTED",
            "stall": "STUCK IN A LOOP",
            "budget": "STEP BUDGET USED",
        }.get(st.get("question_kind"), "INPUT NEEDED FROM THE FOREMAN")
        lines += ["", f"## {kind}", st["question"], f"\nAnswer with: hank resume {run.id} --answer-file <file>"]
    txt = "\n".join(lines)
    Path(run.dir, "report.md").write_text(txt)
    return txt
