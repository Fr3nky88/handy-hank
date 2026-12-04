"""Foreman <-> Hank while a run works: events.jsonl, `hank say` (notes and --stop), `hank status`, `hank watch`."""

import os

from conftest import call, events, hank, reply, run_id


def test_events_status_and_watch(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [
        reply(content="", finish="length", completion=500),  # reasoning cut by max_tokens: no tool call
        reply([call("write_file", path="hello.txt", content="hi\n")]),
        reply([call("finish", summary="ok")]),
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "cut off" in seen[1]["messages"][-1]["content"]  # the model is told its reply was cut

    ev = events(tmp_path)
    assert all("t" in e and "kind" in e for e in ev)
    replies = [e for e in ev if e["kind"] == "reply"]
    assert [e["finish_reason"] for e in replies] == ["length", "tool_calls", "tool_calls"]
    assert replies[0]["completion_tokens"] == 500 and replies[0]["prompt_tokens"] == 100
    assert [e["tool"] for e in ev if e["kind"] == "step"] == ["write_file", "finish"]
    assert {"kind": "anomaly", "what": "cut"}.items() <= next(e for e in ev if e["kind"] == "anomaly").items()
    assert ev[-1]["kind"] == "end" and ev[-1]["status"] == "done"

    rid = run_id(tmp_path)
    r = hank(tmp_path, url, "status", rid)
    assert r.returncode == 0, r.stderr
    assert "done" in r.stdout and "write_file" in r.stdout and "fake" in r.stdout

    r = hank(tmp_path, url, "watch", rid)  # default: anomalies, pauses and the end only
    assert r.returncode == 0, r.stderr
    assert "cut" in r.stdout and "done" in r.stdout and "write_file" not in r.stdout
    r = hank(tmp_path, url, "watch", rid, "--steps")
    assert "write_file" in r.stdout and "finish" in r.stdout


def test_say_delivers_a_note_to_the_running_task(tmp_path, fake, spec):
    script, seen, before, url = fake
    script += [
        reply([call("grep", pattern="*")]),
        reply([call("write_file", path="hello.txt", content="hi\n")]),
        reply([call("finish", summary="ok")]),
    ]
    before[0] = lambda: hank(tmp_path, url, "say", run_id(tmp_path), "Use hi, not hello.")
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    last = seen[1]["messages"][-1]
    assert last["role"] == "user" and "FOREMAN NOTE" in last["content"] and "Use hi, not hello." in last["content"]
    assert any(e["kind"] == "note" for e in events(tmp_path))
    assert not os.listdir(tmp_path / "runs" / run_id(tmp_path) / "inbox")  # delivered notes are removed


def test_stop_pauses_and_resume_continues(tmp_path, fake, spec):
    script, seen, before, url = fake
    script += [reply([call("grep", pattern="*")])]
    before[0] = lambda: hank(tmp_path, url, "say", run_id(tmp_path), "--stop")
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr  # a resumable pause, not a failure
    assert "STOPPED BY THE FOREMAN" in r.stdout
    assert len(seen) == 1

    rid = run_id(tmp_path)
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    r = hank(tmp_path, url, "resume", rid, "Go on: write hi.")
    assert r.returncode == 0, r.stdout + r.stderr
    last = seen[1]["messages"][-1]
    assert last["role"] == "user" and "Go on: write hi." in last["content"]
    assert [e["status"] for e in events(tmp_path) if e["kind"] == "end"] == ["needs_input", "done"]


def test_say_refuses_a_finished_run(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    r = hank(tmp_path, url, "say", run_id(tmp_path), "too late")
    assert r.returncode != 0
    assert "not running" in r.stdout + r.stderr


def test_status_and_report_only_read(tmp_path, fake, spec):
    script, _, _, url = fake  # an agent's sandbox may give Hank a read-only view of the runs (Codex did)
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    for path in [tmp_path / "runs", *(tmp_path / "runs").rglob("*")]:
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        for command in ("status", "report"):
            r = hank(tmp_path, url, command, run_id(tmp_path))
            assert r.returncode == 0 and "Traceback" not in r.stderr, r.stderr
    finally:
        for path in [tmp_path / "runs", *(tmp_path / "runs").rglob("*")]:
            path.chmod(path.stat().st_mode | 0o200)
