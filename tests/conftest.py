"""Shared test helpers: a scripted fake model server, a task spec, and running the hank CLI against them."""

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


def hank(tmp_path, url, *args, config=None):
    """Run the hank CLI against the fake server, with its own config and runs directory."""
    path = tmp_path / "config.yml"
    path.write_text(yaml.safe_dump(config or {"url": url, "model": "fake", "sandbox": False}))
    env = {**os.environ, "HANDYHANK_CONFIG": str(path), "HANDYHANK_RUNS": str(tmp_path / "runs")}
    cmd = [sys.executable, "-m", "handyhank.cli", *args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)


def run_id(tmp_path):
    (rid,) = os.listdir(tmp_path / "runs")
    return rid


def events(tmp_path):
    lines = (tmp_path / "runs" / run_id(tmp_path) / "events.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]
