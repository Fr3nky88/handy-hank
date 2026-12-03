"""Evidence: per-run numbers (`hank stats`) and the foreman's own tokens from its session logs (`hank cost`)."""

import json
import re
import statistics
from collections import Counter
from pathlib import Path

USAGE = {"input": "input_tokens", "cache_write": "cache_creation_input_tokens",
         "cache_read": "cache_read_input_tokens", "output": "output_tokens"}  # fmt: skip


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
    judge_tokens = sum(
        e.get("prompt_tokens", 0) + e.get("completion_tokens", 0) for e in events if e["kind"] == "judge"
    )
    timed = [e for e in events if e["kind"] != "verdict"]  # a verdict comes later, after the review
    return {
        "id": Path(d).name, "title": st["spec"].get("title", ""), "model": st.get("model", ""),
        "status": st["status"], "steps": st["step"], "requests": tk["requests"],
        "tokens": tk["prompt"] + tk["completion"],  # the run's own tokens, judge apart
        "minutes": round((timed[-1]["t"] - st["started"]) / 60, 1) if timed else None,
        "prompt_per_request": round(tk["prompt"] / n), "generated_per_request": round(tk["completion"] / n),
        "median_model_s": round(statistics.median(secs), 1) if secs else None,
        "requests_over_180s": sum(s > 180 for s in secs) if secs else None,
        "no_tool": sum(e["calls"] == 0 for e in replies) if secs else None,
        "tools": dict(Counter(e["tool"] for e in events if e["kind"] == "step").most_common()),
        "finished": st["status"] == "done", "verdict": st.get("verdict"),
        "judge_tokens": judge_tokens,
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


def card(rows):
    """The report card from run_stats rows: one dict per model, sorted by model."""
    by = {}
    for r in rows:
        by.setdefault(r["model"], []).append(r)
    out = []
    for model, rs in sorted(by.items()):
        verdicts = [r["verdict"] for r in rs if r["verdict"]]
        minutes = [r["minutes"] for r in rs if r["minutes"] is not None]
        out.append({
            "model": model, "runs": len(rs), "finished": sum(r["finished"] for r in rs),
            "paused": sum(r["status"] == "needs_input" for r in rs),
            "pass": verdicts.count("pass"), "fail": verdicts.count("fail"),
            "pass_rate": round(verdicts.count("pass") / len(verdicts), 2) if verdicts else None,
            "median_steps": statistics.median(r["steps"] for r in rs),
            "median_minutes": statistics.median(minutes) if minutes else None,
            "tokens_per_run": round(sum(r["tokens"] for r in rs) / len(rs)),
        })  # fmt: skip
    return out


def claude_code_calls(path):
    """(message id, ISO timestamp, usage) of each API call in a Claude Code session log; a call can span lines."""
    for line in Path(path).read_text().splitlines():
        try:
            e = json.loads(line)
        except ValueError:  # a line still being written
            continue
        m = e.get("message")
        if e.get("type") == "assistant" and isinstance(m, dict) and m.get("usage"):
            yield m.get("id"), e.get("timestamp", ""), m["usage"]


def cost(paths, since="", until=""):
    """Token usage in the foreman's session logs, each API call once, with since <= timestamp < until (ISO, UTC)."""
    total, seen = dict.fromkeys(["calls", *USAGE], 0), set()
    for path in paths:
        for mid, ts, usage in claude_code_calls(path):
            if mid not in seen and since <= ts and (not until or ts < until):
                seen.add(mid)
                total["calls"] += 1
                for k, name in USAGE.items():
                    total[k] += usage.get(name, 0)
    return total


def newest_session(cwd):
    """The newest Claude Code session log of the project in `cwd`, with its subagents' logs ([] if there is none)."""
    folder = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    newest = max(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, default=None)
    return [newest, *sorted(newest.with_suffix("").glob("subagents/*.jsonl"))] if newest else []
