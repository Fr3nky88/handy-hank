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


def diagnose(st: dict, kind: str) -> tuple[str, str]:
    """Diagnose a stall; returns (cause, text) with cause in {"model", "spec", "environment"}."""
    tools = [m["content"] for m in st["messages"] if m.get("role") == "tool" and isinstance(m.get("content"), str)][-8:]
    ring = st["ring"]

    model_options = (
        'OPTIONS: give the approach or the tool in a note (`hank resume <id> "..."`); '
        "split the spec into steps; write the hard piece yourself and resume; or take over."
    )
    env_options = (
        "OPTIONS: install or configure the missing tool, or allow it in the spec "
        '(writable_dirs, allow_docker, tools:), then `hank resume <id> "..."`.'
    )
    spec_options = (
        'OPTIONS: fix the spec or the checks, or answer the missing information, then `hank resume <id> "..."`.'
    )

    env_words = ("command not found", "no such file or directory", "permission denied", "not allowed", "denied")
    for content in reversed(tools):
        if content.startswith("rc=127"):
            text = f"LIKELY CAUSE: the environment (bash: command not found (rc=127))\n{env_options}"
            return "environment", text
        for line in content.splitlines():
            if any(w in line.lower() for w in env_words):
                text = f"LIKELY CAUSE: the environment ({line.strip()[:100]})\n{env_options}"
                return "environment", text

    if kind == "model" or st["cuts"] > 0 or (ring and ring[-1][1] is None):
        ev = f"{st['cuts']} replies cut at the reply limit" if st["cuts"] > 0 else "replies without a tool call"
        text = f"LIKELY CAUSE: the model ({ev})\n{model_options}"
        return "model", text

    refused = [t for t in tools if t.startswith("FINISH REFUSED")]
    last_action = ring[-1][0] if ring else ""
    if len(refused) >= 2 or last_action.startswith("run_checks"):
        name = None
        for content in reversed(tools):
            if content.startswith("FINISH REFUSED"):
                m = re.search(r"\[([^\]]+)\] FAILED", content)
                if m:
                    name = m.group(1)
                break
        ev = f"check '{name}' fails at every finish" if name else "the checks fail at every finish"
        text = f"LIKELY CAUSE: the spec or the checks ({ev})\n{spec_options}"
        return "spec", text

    text = f"LIKELY CAUSE: the model (no progress)\n{model_options}"
    return "model", text
