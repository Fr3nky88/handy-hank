"""Report rendering (markdown)."""

import subprocess
import time
from itertools import islice

from .tools import folder_files, output_sizes


def changed_files(st):
    """The run's changed files: git's diff and new files; in a plain folder, the files modified since the start."""
    wt = st["wt"]

    def git(*c):
        return subprocess.run(["git", *c], cwd=wt, capture_output=True, text=True)

    new = git("ls-files", "--others", "--exclude-standard")
    if new.returncode:  # not a git repository
        files = list(islice(folder_files(wt, st["started"]), 30))
        return ["created or modified: " + ", ".join(files) if files else "(no changed files)"]
    stat = git("diff", "--stat", st["base_commit"]).stdout if st.get("base_commit") else ""
    new_files = ["new files: " + ", ".join(new.stdout.split()[:30])] if new.stdout.strip() else []
    return [stat.strip() or "(no tracked changes)", *new_files]


def review_notes(st):
    """One line per note for the foreman's review: files outside the spec, a diff over its budget, searches for
    the hidden checks."""
    notes = st.get("notes") or {}
    lines = []
    if notes.get("outside"):
        lines.append("- files outside the spec: " + ", ".join(notes["outside"]))
    if notes.get("diff_lines") is not None and notes["diff_lines"] > notes.get("budget", 0):
        lines.append(f"- diff over budget: {notes['diff_lines']} lines changed, the budget is {notes['budget']}")
    if searches := st.get("check_searches"):
        shown = "; ".join(searches[:5]) + (f"; and {len(searches) - 5} more" if len(searches) > 5 else "")
        lines.append("- searches for the checks: " + shown)
    return lines


def report(run, st):
    wt = st["wt"]
    tk = st["tokens"]
    steps_line = (
        f"steps: {st['step']} | segment {st['segment']} | minutes: {round((time.time() - st['started']) / 60, 1)}"
    )
    if n := len(st["spec"].get("steps") or []):
        steps_line += f" | STEP {len(st['steps_done']) + 1} of {n}"
    if st.get("model"):
        steps_line += f" | model: {st['model']}"
    steps_line += f" | {tk['requests']} model requests, {tk['prompt']} tokens read, {tk['completion']} generated"
    if "cost" in tk:
        steps_line += f", ${tk['cost']:.4f}"
    if tk.get("cached"):
        steps_line += f", {tk['cached']} read from the cache"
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
    if not st["spec"].get("brief"):  # a brief changes nothing: the folder's own edits are not its work
        lines += ["", "## Changed files", *changed_files(st)]
    if notes := review_notes(st):
        lines += ["", "## Notes for the review", *notes]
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
    return "\n".join(lines)
