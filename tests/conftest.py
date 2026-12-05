"""Shared test helpers: a scripted fake model server, a task spec, and running the hank CLI against them."""

import json
import os
import shutil
import signal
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


def sandbox_works():
    """sandbox-exec on macOS, or bubblewrap that can start here (not inside another sandbox, not without user
    namespaces): the tests of the real sandbox run only then."""
    if sys.platform == "darwin":
        return True
    if sys.platform != "linux" or not shutil.which("bwrap"):
        return False
    return subprocess.run(["bwrap", "--ro-bind", "/", "/", "true"], capture_output=True).returncode == 0


PAGES = {}  # answers of the fake server by path, such as a context endpoint (empty: Hank assumes the size)
POSTED = {}  # the last body POSTed to each path other than the chat completions, such as Ollama's /api/show


@pytest.fixture
def fake():
    """Chat completions server: replies are popped from `script`; `before[i]()` runs before answering request i.

    A script entry can also be a failure: an int answers with that HTTP status, "close" drops the connection.
    A GET, or a POST to another path than the chat completions, is answered from PAGES (404 when not there).
    """
    script, seen, before = [], [], {}
    PAGES.clear()
    POSTED.clear()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if not self.path.endswith("/chat/completions"):
                POSTED[self.path] = body
                return self.do_GET()
            i = len(seen)
            seen.append(body)
            item = script.pop(0)
            if i in before:
                before[i]()
            if item == "close":
                return
            if isinstance(item, int):
                self.send_error(item)
                return
            body = json.dumps(item).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path not in PAGES:
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(PAGES[self.path]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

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


def hank(tmp_path, url, *args, config=None, background=False):
    """Run the hank CLI against the fake server, with its own config and runs directory.

    background=True returns the running process, with Ctrl-C enabled (a shell's background jobs ignore it).
    """
    path = tmp_path / "config.yml"
    path.write_text(yaml.safe_dump(config or {"url": url, "model": "fake", "sandbox": False}))
    env = {**os.environ, "HANDYHANK_CONFIG": str(path), "HANDYHANK_RUNS": str(tmp_path / "runs")}
    cmd = [sys.executable, "-m", "handyhank.cli", *args]
    if background:
        pipe, ctrl_c = subprocess.PIPE, lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)
        return subprocess.Popen(cmd, env=env, stdout=pipe, stderr=pipe, text=True, preexec_fn=ctrl_c)
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)


def run_id(tmp_path):
    (rid,) = os.listdir(tmp_path / "runs")
    return rid


def events(tmp_path):
    lines = (tmp_path / "runs" / run_id(tmp_path) / "events.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]
