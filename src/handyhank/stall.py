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
