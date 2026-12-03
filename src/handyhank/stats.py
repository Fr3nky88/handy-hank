"""Evidence: per-run numbers (`hank stats`) and the foreman's own tokens from its session logs (`hank cost`)."""

import json
import statistics
from collections import Counter
from pathlib import Path


def read_events(d):
    """A run's events, oldest first; a line still being written is left for later."""
    path = Path(d, "events.jsonl")
    text = path.read_text() if path.exists() else ""
    return [json.loads(line) for line in text.splitlines()[: text.count("\n")]]


def run_stats(d):
    """One run's numbers from state.json and events.jsonl; a run older than events.jsonl gets the state's only."""
    st, events = json.loads(Path(d, "state.json").read_text()), read_events(d)
    replies = [e for e in events if e["kind"] == "reply"]
    secs = [e["secs"] for e in replies]
    tk, n = st["tokens"], max(st["tokens"]["requests"], 1)
    return {
        "id": Path(d).name, "title": st["spec"].get("title", ""), "model": st.get("model", ""),
        "status": st["status"], "steps": st["step"], "requests": tk["requests"],
        "minutes": round((events[-1]["t"] - st["started"]) / 60, 1) if events else None,
        "prompt_per_request": round(tk["prompt"] / n), "generated_per_request": round(tk["completion"] / n),
        "median_model_s": round(statistics.median(secs), 1) if secs else None,
        "requests_over_180s": sum(s > 180 for s in secs) if secs else None,
        "no_tool": sum(e["calls"] == 0 for e in replies) if secs else None,
        "tools": dict(Counter(e["tool"] for e in events if e["kind"] == "step").most_common()),
        "finished": st["status"] == "done",
    }  # fmt: skip


def cell(v):
    """A table cell: empty for None, the first four items of a dict."""
    if isinstance(v, dict):
        return ", ".join(f"{k} {n}" for k, n in list(v.items())[:4])
    return "" if v is None else str(v)


def table(rows):
    """Dicts with the same keys as aligned text columns, under a header line."""
    lines = [list(rows[0]) if rows else [], *[[cell(v) for v in r.values()] for r in rows]]
    widths = [max(len(c[i]) for c in lines) for i in range(len(lines[0]))]
    return "\n".join("  ".join(v.ljust(w) for v, w in zip(c, widths, strict=True)).rstrip() for c in lines)
