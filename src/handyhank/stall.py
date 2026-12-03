"""Stall detection, after OpenHands' StuckDetector: loops in the last steps since the last foreman message."""

import json
import re


def step_key(name: str, args: dict, head: str) -> list:
    """A tool step as [action, result, error]; head is the first line of the tool's result.

    A bash result is its exit code line; other results lose their digits (timings, counts, pids).
    """
    action = f"{name} {json.dumps(args, sort_keys=True)}"
    if name == "bash":
        return [action, head, head != "rc=0"]
    return [action, re.sub(r"\d+", "", head), head.startswith("ERROR")]


def stalled(ring: list, lim: dict) -> str:
    """A description of the loop at the end of the ring, or "" if there is none.

    ring: one [action, result, error] per step, oldest first; a reply without tool calls is [its text, None, False].
    """

    def same(n, key=lambda s: s):  # the last n entries are equal under key
        return len(ring) >= n and all(key(x) == key(ring[-1]) for x in ring[-n:])

    if same(lim["stall_monologue"]) and ring[-1][1] is None:
        return f"wrote the same reply without a tool call {lim['stall_monologue']} times"
    if same(lim["stall_repeat"]):
        return f"ran {ring[-1][0][:200]} {lim['stall_repeat']} times with the same result"
    if ring[-1][2] and same(lim["stall_error"], key=lambda s: (s[0], s[2])):
        return f"ran {ring[-1][0][:200]} {lim['stall_error']} times, failing each time"
    n = lim["stall_pingpong"]
    last = ring[-n:]
    if len(last) == n and last[0] != last[1] and last == last[:2] * (n // 2):
        return f"alternated {last[0][0][:200]} and {last[1][0][:200]} for {n} steps"
    return ""


RESUME = '`hank resume <id> "..."`'
OPTIONS = {
    "model": f"OPTIONS: name the approach or the tool in a note ({RESUME}); split the step; "
    "write the hard piece yourself and resume; or take over.",
    "environment": f"OPTIONS: install the missing program, then {RESUME}.",
    "spec": "OPTIONS: fix the spec or the checks (a folder the task needs goes in writable_dirs), or give the missing "
    f"information or the right path, then {RESUME}.",
}


def diagnose(st: dict, kind: str) -> tuple[str, str]:
    """The likely cause of a model, stall or budget pause, and the foreman's options: (cause, text).

    The evidence is the run's own, in any locale: cut replies or replies without a tool call (the model), bash exit
    codes 126/127 (the environment), refused writes or finishes (the spec or its checks). Default: the model.
    """
    results = [m["content"] for m in st["messages"] if m.get("role") == "tool" and isinstance(m["content"], str)][-8:]
    ring = st["ring"]
    cause, why = "model", "no progress"
    env = next((r for r in reversed(results) if r.startswith(("rc=126", "rc=127"))), "")
    outside = any("not allowed outside" in r for r in results)  # a wrong path, or a folder the spec did not allow
    refused = [r for r in results if r.startswith("FINISH REFUSED")]
    if kind == "model" or st["cuts"]:
        why = f"{st['cuts']} replies cut at the reply limit"
    elif ring and ring[-1][1] is None:
        why = "replies without a tool call"
    elif env:
        cause, why = "environment", " ".join(env.splitlines()[:2])[:150]
    elif outside:
        cause, why = "spec", "writes outside the allowed folders were refused"
    elif len(refused) >= 2:
        name = re.search(r"\[([^\]]+)\] FAILED", refused[-1])
        cause, why = "spec", f"check '{name[1]}' fails at every finish" if name else "the checks fail at every finish"
    return cause, f"LIKELY CAUSE: the {'spec or the checks' if cause == 'spec' else cause} ({why})\n{OPTIONS[cause]}"
