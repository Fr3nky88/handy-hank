"""End to end: `hank` against a scripted fake OpenAI-compatible server (no GPU, no sandbox needed)."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml


def tool_call(name, **args):
    call = {"id": f"call-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    return {
        "choices": [{"message": {"content": "", "tool_calls": [call]}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10},
    }


@pytest.fixture
def llm():
    """A fake chat-completions server: replies are popped from `script`, requests are recorded in `seen`."""
    script, seen = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if not self.path.endswith("/chat/completions"):  # such as Ollama's /api/show: not this server
                self.send_error(404)
                return
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps(script.pop(0)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield script, seen, f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
    server.shutdown()


@pytest.fixture
def task(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    spec = {"title": "hello", "repo": str(repo), "goal": "Create hello.txt containing hi.", "max_steps": 5,
            "checks": [{"name": "file", "cmd": "grep -q hi hello.txt"}]}  # fmt: skip
    path = tmp_path / "spec.yml"
    path.write_text(yaml.safe_dump(spec))
    return repo, path


def hank(tmp_path, url, *args):
    config = tmp_path / "config.yml"
    config.write_text(yaml.safe_dump({"url": url, "model": "fake", "sandbox": False}))
    env = {**os.environ, "HANDYHANK_CONFIG": str(config), "HANDYHANK_RUNS": str(tmp_path / "runs")}
    cmd = [sys.executable, "-m", "handyhank.cli", *args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)


def test_finish_is_gated_by_checks(tmp_path, llm, task):
    script, seen, url = llm
    repo, spec = task
    script += [
        tool_call("finish", summary="too early"),
        tool_call("write_file", path="hello.txt", content="hi\n"),
        tool_call("finish", summary="wrote hello.txt"),
    ]
    r = hank(tmp_path, url, "run", str(spec))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "status: done" in r.stdout
    assert (repo / "hello.txt").read_text() == "hi\n"
    assert seen[1]["messages"][-1]["content"].startswith("FINISH REFUSED")
    offered = {t["function"]["name"] for t in seen[0]["tools"]}
    assert {"bash", "read_file", "write_file", "edit_file", "ask_foreman", "finish"} <= offered
    assert "web_fetch" not in offered  # web tools go only to research tasks


def test_pause_and_resume(tmp_path, llm, task):
    script, seen, url = llm
    repo, spec = task
    script.append(tool_call("ask_foreman", question="Which text?"))
    r = hank(tmp_path, url, "run", str(spec))
    assert r.returncode == 3, r.stdout + r.stderr
    assert "Which text?" in r.stdout
    run_id = r.stdout.split()[2].rstrip(":")  # first line: "# handyhank <id>: <title>"
    script += [tool_call("write_file", path="hello.txt", content="hi"), tool_call("finish", summary="ok")]
    r = hank(tmp_path, url, "resume", run_id, "Write hi.")
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[-2]["messages"][-1]["content"] == "FOREMAN ANSWER:\nWrite hi."


def test_out_of_steps_without_progress_pauses(tmp_path, llm, task):
    script, _, url = llm
    _, spec = task
    script += [tool_call("grep", pattern=p) for p in "abcde"]  # varied: a loop would be a stall, not the budget
    r = hank(tmp_path, url, "run", str(spec))
    assert r.returncode == 3, r.stdout + r.stderr  # the checks did not improve: a resumable pause, not exit 4
    assert "status: needs_input" in r.stdout
