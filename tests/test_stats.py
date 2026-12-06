"""Evidence: `hank stats` (per-run numbers from state.json and events.jsonl) and `hank cost` (the foreman's tokens)."""

import json
import os
import re
import subprocess
import sys

T0 = 1796256000.0  # when the fixture run started


def hank(tmp_path, *args, cwd=None):
    """The hank CLI with its own runs directory and home (where Claude Code keeps its session logs)."""
    env = {**os.environ, "HANDYHANK_RUNS": str(tmp_path / "runs"), "HOME": str(tmp_path / "home")}
    cmd = [sys.executable, "-m", "handyhank.cli", *args]
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=60)


def write_run(tmp_path, rid, state, events=None):
    d = tmp_path / "runs" / rid
    d.mkdir(parents=True)
    (d / "state.json").write_text(json.dumps({"spec": {"title": rid[16:]}, "started": T0, **state}))
    if events is not None:
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))


def reply_event(t, secs, calls):
    return {"t": T0 + t, "kind": "reply", "secs": secs, "prompt_tokens": 1000, "completion_tokens": 200,
            "finish_reason": "tool_calls" if calls else "stop", "calls": calls}  # fmt: skip


def step_event(t, step, tool, result="rc=0"):
    return {"t": T0 + t, "kind": "step", "step": step, "tool": tool, "args": "{}", "secs": 0.1, "result": result}


def runs(tmp_path):
    """A run with events (4 requests: one of 200 s, one with no tool call, one with two calls) and an older one."""
    events = [
        reply_event(5, 5.0, 1),
        step_event(5, 1, "bash"),
        reply_event(205, 200.0, 0),
        {"t": T0 + 205, "kind": "anomaly", "what": "no_tool"},
        reply_event(225, 20.0, 2),
        step_event(225, 2, "bash"),
        step_event(226, 3, "edit_file"),
        reply_event(234, 8.0, 1),
        step_event(234, 4, "finish", "finished"),
        {"t": T0 + 240, "kind": "end", "status": "done", "reason": None},
    ]
    tokens = {"prompt": 4000, "completion": 800, "requests": 4}
    state = {"model": "m (fake-model, small)", "status": "done", "step": 4, "tokens": tokens}
    write_run(tmp_path, "20261203-100000-new-run", state, events)
    tokens = {"prompt": 600000, "completion": 6000, "requests": 60}
    write_run(tmp_path, "20261202-090000-old-run", {"status": "max_steps", "step": 60, "tokens": tokens})


def test_stats_gives_one_row_per_run_from_its_state_and_events(tmp_path):
    runs(tmp_path)
    r = hank(tmp_path, "stats", "--json")
    assert r.returncode == 0, r.stderr
    old, new = [json.loads(line) for line in r.stdout.splitlines()]  # oldest first
    assert new == {
        "id": "20261203-100000-new-run",
        "title": "new-run",
        "model": "m (fake-model, small)",
        "status": "done",
        "steps": 4,
        "requests": 4,
        "tokens": 4800,  # prompt + completion, judge tokens apart
        "cost": None,  # a local server reports no cost
        "cached_tokens": 0,
        "outside_files": 0,  # a run without a "notes" event: nothing noted
        "diff_lines": None,
        "check_searches": 0,
        "minutes": 4.0,  # from the start to the last event
        "prompt_per_request": 1000,
        "generated_per_request": 200,
        "median_model_s": 14.0,  # of 5, 200, 20, 8
        "requests_over_180s": 1,
        "no_tool": 1,
        "tools": {"bash": 2, "edit_file": 1, "finish": 1},
        "finished": True,
        "verdict": None,  # the foreman's, from hank verdict
        "judge_tokens": 0,  # the tokens of judge checks, apart from the run's own
        "review_minutes": None,  # no verdict yet
        "review_output": None,
        "review_input": None,
    }
    # a run older than events.jsonl: what state.json has, the rest empty
    assert old["id"] == "20261202-090000-old-run" and old["status"] == "max_steps" and old["finished"] is False
    per_request = (old["prompt_per_request"], old["generated_per_request"])
    assert (old["steps"], old["requests"], per_request) == (60, 60, (10000, 100))
    assert [old[k] for k in ("minutes", "median_model_s", "requests_over_180s", "no_tool")] == [None] * 4
    assert not old["tools"]


def test_stats_prints_a_table_and_takes_run_ids(tmp_path):
    runs(tmp_path)
    r = hank(tmp_path, "stats")
    assert r.returncode == 0, r.stderr
    header, old, new = r.stdout.splitlines()
    assert "steps" in header and "tools" in header
    assert old.startswith("20261202-090000-old-run") and new.startswith("20261203-100000-new-run")
    assert "bash 2" in new and "edit_file 1" in new and "14.0" in new
    r = hank(tmp_path, "stats", "--json", "20261203-100000-new-run")
    assert [json.loads(line)["id"] for line in r.stdout.splitlines()] == ["20261203-100000-new-run"]
    r = hank(tmp_path, "stats", "nope")
    assert r.returncode != 0 and "no task nope" in r.stderr


def message(mid, ts, inp, write, read, out):
    usage = {"input_tokens": inp, "cache_creation_input_tokens": write, "cache_read_input_tokens": read,
             "output_tokens": out, "service_tier": "standard"}  # fmt: skip
    msg = {"id": mid, "role": "assistant", "content": [{"type": "text", "text": "..."}], "usage": usage}
    return json.dumps({"type": "assistant", "timestamp": ts, "message": msg}) + "\n"


def session(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines))
    return str(path)


def test_cost_sums_each_api_call_once_within_the_time_window(tmp_path):
    a = session(
        tmp_path / "a.jsonl",
        json.dumps({"type": "user", "timestamp": "2026-12-01T09:59:00.000Z", "message": {"content": "hi"}}) + "\n",
        message("m1", "2026-12-01T10:00:00.000Z", 10, 100, 1000, 50),
        message("m1", "2026-12-01T10:00:00.000Z", 10, 100, 1000, 50),  # the same API call, another content block
        message("m2", "2026-12-02T10:00:00.000Z", 1, 0, 2000, 20),
        message("m3", "2026-12-03T10:00:00.000Z", 5, 300, 3000, 70),
        '{"type": "assistant", "timest',  # a line still being written
    )
    b = session(tmp_path / "b.jsonl", message("m3", "2026-12-03T10:00:00.000Z", 5, 300, 3000, 70))

    def cost(*args):
        r = hank(tmp_path, "cost", "--json", *args)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    total = {"calls": 3, "input": 16, "cache_write": 400, "cache_read": 6000, "output": 140}
    assert cost(a) == total
    assert cost(a, b) == total  # a call in two logs counts once
    assert cost(a, "--since", "2026-12-02")["calls"] == 2
    assert cost(a, "--until", "2026-12-03")["calls"] == 2
    assert cost(a, "--since", "2026-12-02T00:00:00Z", "--until", "2026-12-03T00:00:00Z") == {
        "calls": 1, "input": 1, "cache_write": 0, "cache_read": 2000, "output": 20}  # fmt: skip
    r = hank(tmp_path, "cost", a)
    assert r.returncode == 0, r.stderr
    assert all(str(n) in r.stdout for n in total.values()) and "cache_read" in r.stdout


def test_cost_without_paths_reads_the_newest_session_of_this_folder(tmp_path):
    project = tmp_path / "my_project.v2"
    project.mkdir()
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(project))  # Claude Code's folder name for a project
    logs = tmp_path / "home" / ".claude" / "projects" / slug
    old = session(logs / "old.jsonl", message("m1", "2026-12-01T10:00:00.000Z", 1, 1, 1, 1))
    os.utime(old, (T0, T0))
    session(logs / "new.jsonl", message("m2", "2026-12-02T10:00:00.000Z", 2, 20, 200, 2))
    session(logs / "new" / "subagents" / "agent-a1.jsonl", message("m3", "2026-12-02T11:00:00.000Z", 3, 30, 300, 3))
    r = hank(tmp_path, "cost", "--json", cwd=project)
    assert r.returncode == 0, r.stderr
    # the newest session and its subagents' logs, not the older session
    assert json.loads(r.stdout) == {"calls": 2, "input": 5, "cache_write": 50, "cache_read": 500, "output": 5}
    r = hank(tmp_path, "cost", cwd=tmp_path)
    assert r.returncode != 0 and "no Claude Code session" in r.stderr


def verdict_runs(tmp_path):
    """Four runs of one model (done, done, paused, still running), one of another; minutes from their end events."""
    tokens = {"prompt": 900, "completion": 100, "requests": 3}
    for rid, status, step, secs in [("a", "done", 10, 600), ("b", "done", 20, 1200), ("c", "needs_input", 30, 1800)]:
        state = {"model": "m (fake-model, small)", "status": status, "step": step, "tokens": tokens}
        write_run(tmp_path, f"20261203-110000-{rid}", state, [{"t": T0 + secs, "kind": "end", "status": status}])
    state = {"model": "m (fake-model, small)", "status": "running", "step": 1, "tokens": tokens}
    write_run(tmp_path, "20261203-110000-e", state, [])
    tokens = {"prompt": 80, "completion": 20, "requests": 1}
    state = {"model": "big (other-model, large)", "status": "done", "step": 5, "tokens": tokens}
    write_run(tmp_path, "20261203-110000-d", state, [{"t": T0 + 60, "kind": "end", "status": "done"}])


def test_a_verdict_is_kept_in_the_state_and_as_an_event_and_a_new_one_replaces_it(tmp_path):
    verdict_runs(tmp_path)
    run = tmp_path / "runs" / "20261203-110000-a"
    r = hank(tmp_path, "verdict", "20261203-110000-a", "fail", "had to fix the tests")
    assert r.returncode == 0, r.stderr
    state = json.loads((run / "state.json").read_text())
    assert state["verdict"] == "fail" and state["verdict_note"] == "had to fix the tests"
    r = hank(tmp_path, "verdict", "20261203-110000-a", "pass")
    assert r.returncode == 0, r.stderr
    state = json.loads((run / "state.json").read_text())
    assert state["verdict"] == "pass" and "had to fix" not in json.dumps(state), "the old verdict was not replaced"
    verdicts = [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()][1:]
    assert [(e["kind"], e["verdict"], e["note"]) for e in verdicts] == [
        ("verdict", "fail", "had to fix the tests"),
        ("verdict", "pass", ""),
    ]
    row = json.loads(hank(tmp_path, "stats", "--json", "20261203-110000-a").stdout)
    assert row["verdict"] == "pass"
    assert row["minutes"] == 10.0, "a verdict given later counts in the run's minutes"


def test_a_verdict_is_refused_for_a_running_run_an_unknown_run_or_another_word(tmp_path):
    verdict_runs(tmp_path)
    r = hank(tmp_path, "verdict", "20261203-110000-e", "pass")
    assert r.returncode != 0 and "running" in r.stderr, r.stderr
    assert "verdict" not in json.loads((tmp_path / "runs" / "20261203-110000-e" / "state.json").read_text())
    assert hank(tmp_path, "verdict", "20261203-110000-x", "pass").returncode != 0
    assert hank(tmp_path, "verdict", "20261203-110000-a", "good").returncode != 0
    assert json.loads(hank(tmp_path, "stats", "--json", "20261203-110000-b").stdout)["verdict"] is None


def test_the_report_card_has_one_row_per_model(tmp_path):
    verdict_runs(tmp_path)
    for rid, word in [("a", "pass"), ("b", "fail"), ("d", "pass")]:
        assert hank(tmp_path, "verdict", f"20261203-110000-{rid}", word).returncode == 0
    r = hank(tmp_path, "stats", "--card", "--json")
    assert r.returncode == 0, r.stderr
    big, small = [json.loads(line) for line in r.stdout.splitlines()]  # sorted by model
    for row in (small, big):  # each review ends at a verdict given just now: its length depends on the clock
        assert row.pop("median_review_minutes") > 0 and row.pop("median_review_output") is None  # no session logs
    assert small == {
        "model": "m (fake-model, small)",
        "runs": 4,
        "finished": 2,
        "paused": 1,
        "pass": 1,
        "fail": 1,
        "pass_rate": 0.5,  # among the runs with a verdict
        "median_steps": 15,  # of 10, 20, 30, 1
        "median_minutes": 20,  # of 10, 20, 30 (the running run has no events yet)
        "tokens_per_run": 1000,  # the mean of prompt + completion
    }
    assert big == {"model": "big (other-model, large)", "runs": 1, "finished": 1, "paused": 0, "pass": 1, "fail": 0,
                   "pass_rate": 1.0, "median_steps": 5, "median_minutes": 1, "tokens_per_run": 100}  # fmt: skip
    r = hank(tmp_path, "stats", "--card", "20261203-110000-c")
    assert r.returncode == 0, r.stderr
    header, row = r.stdout.splitlines()
    assert header.split()[:3] == ["model", "runs", "finished"] and "pass_rate" in header
    assert row.startswith("m (fake-model, small)") and " 1 " in row, "the card does not take run ids"
