"""The foreman's review of each run (issue #11): from the run's last end to its verdict, in minutes, and the
foreman's tokens in that window, read from its Claude Code session logs as `hank cost` reads them."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from conftest import hank

from handyhank.stats import run_stats

T0 = 1796385000.0  # the run's last end; the verdict comes 300 s later


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def make_run(runs, rid="20261204-150000-review", ends=(T0,), verdict_at=T0 + 300):
    """A finished run's folder: state.json and events.jsonl with its end events and, unless None, a verdict."""
    d = runs / rid
    (d / "tmp").mkdir(parents=True)
    (d / "inbox").mkdir()
    st = {"spec": {"title": "review"}, "status": "done", "step": 7, "started": T0 - 600, "model": "fake",
          "tokens": {"prompt": 1000, "completion": 100, "requests": 7},
          "verdict": "pass" if verdict_at else None}  # fmt: skip
    (d / "state.json").write_text(json.dumps(st))
    events = [{"t": T0 - 600, "kind": "start"}, *({"t": t, "kind": "end", "status": "done"} for t in ends)]
    if verdict_at:
        events.append({"t": verdict_at, "kind": "verdict", "verdict": "pass", "note": ""})
    (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return d


def call(mid, t, output, read=0):
    """One API call of the foreman, as a Claude Code session log line."""
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 20, "cache_read_input_tokens": read,
             "output_tokens": output}  # fmt: skip
    return json.dumps({"type": "assistant", "timestamp": iso(t), "message": {"id": mid, "usage": usage}}) + "\n"


def session_log(path):
    """Spec before the run's end, two calls of review, one call after the verdict."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [call("m1", T0 - 900, 5000), call("m2", T0 + 60, 300, read=1000), call("m3", T0 + 200, 200, read=2000)]
    path.write_text("".join(lines) + call("m4", T0 + 400, 9000))
    return path


def stats_rows(tmp_path, *args):
    r = hank(tmp_path, "http://127.0.0.1:1/v1/chat/completions", "stats", *args, "--json")
    assert r.returncode == 0, r.stdout + r.stderr
    return [json.loads(line) for line in r.stdout.splitlines()]


def test_the_review_lasts_from_the_last_end_to_the_verdict(tmp_path):
    runs = tmp_path / "runs"
    assert run_stats(make_run(runs))["review_minutes"] == 5.0
    paused = make_run(runs, "20261204-150001-paused", ends=(T0 - 400, T0))  # a pause, a resume, then the end
    assert run_stats(paused)["review_minutes"] == 5.0
    assert run_stats(make_run(runs, "20261204-150002-open", verdict_at=None))["review_minutes"] is None


def test_the_foremans_tokens_in_the_review(tmp_path):
    rid = make_run(tmp_path / "runs").name
    log = session_log(tmp_path / "session.jsonl")
    (row,) = stats_rows(tmp_path, rid, "--sessions", str(log))
    assert row["review_minutes"] == 5.0
    assert row["review_output"] == 500  # m2 and m3: not the spec before, not the call after the verdict
    assert row["review_input"] == 2 * (10 + 20) + 1000 + 2000  # plain input, cache writes and cache reads


def test_without_session_logs_the_tokens_are_unknown(tmp_path):
    rid = make_run(tmp_path / "runs").name
    (row,) = stats_rows(tmp_path, rid, "--sessions", str(tmp_path / "no-such-log.jsonl"))
    assert row["review_minutes"] == 5.0 and row["review_output"] is None and row["review_input"] is None


def test_by_default_the_logs_of_this_folders_claude_code_project(tmp_path, monkeypatch):
    rid = make_run(tmp_path / "runs").name
    monkeypatch.setenv("HOME", str(tmp_path))  # Claude Code's projects under a home of the test's own
    project = tmp_path / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
    session_log(project / "older-session.jsonl")
    sub = project / "older-session" / "subagents" / "agent-1.jsonl"  # a subagent's calls count too
    sub.parent.mkdir(parents=True)
    sub.write_text(call("s1", T0 + 100, 40))
    flow = project / "older-session" / "subagents" / "workflows" / "wf_1" / "agent-2.jsonl"  # and a workflow's agents
    flow.parent.mkdir(parents=True)
    flow.write_text(call("w1", T0 + 150, 60))
    (row,) = stats_rows(tmp_path, rid)
    assert row["review_output"] == 600


def test_the_card_has_the_median_review(tmp_path):
    runs = tmp_path / "runs"
    make_run(runs)
    make_run(runs, "20261204-150001-second", verdict_at=T0 + 900)
    log = session_log(tmp_path / "session.jsonl")
    (row,) = stats_rows(tmp_path, "--card", "--sessions", str(log))
    assert row["median_review_minutes"] == 10.0  # 5 and 15 minutes
    assert row["median_review_output"] is not None


def test_stats_without_ids_still_lists_every_run(tmp_path):
    make_run(tmp_path / "runs")
    make_run(tmp_path / "runs", "20261204-150001-second")
    rows = stats_rows(tmp_path, "--sessions", str(Path(tmp_path, "none.jsonl")))
    assert len(rows) == 2 and all("review_minutes" in r for r in rows)
