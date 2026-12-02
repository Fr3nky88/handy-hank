"""Foreman <-> Hank while a run works: events.jsonl, `hank say` (notes and --stop), `hank status`, `hank watch`."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml


def reply(calls=(), content="", finish="tool_calls", completion=10):
    message = {"content": content, "tool_calls": list(calls)} if calls else {"content": content}
    usage = {"prompt_tokens": 100, "completion_tokens": completion}
    return {"choices": [{"message": message, "finish_reason": finish}], "usage": usage}


def call(name, **args):
    return {"id": f"call-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


@pytest.fixture
def fake():
    """Chat completions server: replies are popped from `script`; `before[i]()` runs before answering request i."""
    script, seen, before = [], [], {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            i = len(seen)
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            if i in before:
                before[i]()
            body = json.dumps(script.pop(0)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # no context endpoints: Hank falls back to its default
            self.send_response(404)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield script, seen, before, f"http://127.0.0.1:{srv.server_port}/v1/chat/completions"
    srv.shutdown()


@pytest.fixture
def spec(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    data = {"title": "hello", "repo": str(repo), "goal": "Create hello.txt containing hi.", "max_steps": 6,
            "checks": [{"name": "file", "cmd": "grep -q hi hello.txt"}]}  # fmt: skip
    path = tmp_path / "spec.yml"
    path.write_text(yaml.safe_dump(data))
    return str(path)


def hank(tmp_path, url, *args):
    config = tmp_path / "config.yml"
    config.write_text(yaml.safe_dump({"url": url, "model": "fake", "sandbox": False}))
    env = {**os.environ, "HANDYHANK_CONFIG": str(config), "HANDYHANK_RUNS": str(tmp_path / "runs")}
    cmd = [sys.executable, "-m", "handyhank.cli", *args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)


def run_id(tmp_path):
    (rid,) = os.listdir(tmp_path / "runs")
    return rid


def events(tmp_path):
    lines = (tmp_path / "runs" / run_id(tmp_path) / "events.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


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
        reply([call("glob", pattern="*")]),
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
    script += [reply([call("glob", pattern="*")])]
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
