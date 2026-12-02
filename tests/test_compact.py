"""compact() must shrink in one pass and then leave history untouched, so the server's prompt cache stays valid."""

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from handyhank import agent
from handyhank.agent import compact


def conversation(n, size=5000):
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i in range(n):
        msgs.append({"role": "assistant", "content": f"step {i}"})
        msgs.append({"role": "tool", "content": "x" * size})
    return msgs


def total(msgs):
    return sum(len(m["content"]) for m in msgs)


def test_under_limit_is_untouched():
    msgs = conversation(5)
    before = copy.deepcopy(msgs)
    compact(msgs, limit=100_000)
    assert msgs == before


def test_over_limit_shrinks_to_target_and_then_stays_stable():
    msgs = conversation(40)  # ~200k characters
    compact(msgs, limit=150_000)
    assert total(msgs) < 150_000 * 0.65  # one pass down to ~60%, well below the limit
    assert msgs[-1]["content"] == "x" * 5000  # recent results are kept whole
    snapshot = copy.deepcopy(msgs)
    msgs += conversation(2)[2:]  # a couple more steps, still under the limit
    compact(msgs, limit=150_000)
    assert msgs[: len(snapshot)] == snapshot  # old messages unchanged: the prompt cache prefix survives


@pytest.fixture
def lmstudio(monkeypatch):
    """A fake LM Studio REST API that reports the loaded context length of the configured model."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            ok = self.path == "/api/v0/models/m"
            body = json.dumps({"id": "m", "loaded_context_length": 8192, "max_context_length": 1_048_576}).encode()
            self.send_response(200 if ok else 404)
            self.end_headers()
            self.wfile.write(body if ok else b"{}")

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setitem(agent.CFG, "url", f"http://127.0.0.1:{srv.server_port}/v1/chat/completions")
    monkeypatch.setitem(agent.CFG, "model", "m")
    monkeypatch.setitem(agent.CFG, "max_tokens", 24000)
    monkeypatch.delitem(agent.CFG, "context", raising=False)
    agent.context_window.cache_clear()
    yield
    agent.context_window.cache_clear()
    srv.shutdown()


def test_context_comes_from_the_loaded_model(lmstudio):
    assert agent.context_window() == 8192
    assert agent.reply_room() == 2048  # max_tokens capped at a quarter of the context


def test_context_falls_back_and_can_be_configured(lmstudio, monkeypatch):
    monkeypatch.setitem(agent.CFG, "model", "unknown")
    assert agent.context_window() == 32_768
    agent.context_window.cache_clear()
    monkeypatch.setitem(agent.CFG, "context", 131_072)
    assert agent.context_window() == 131_072
    assert agent.reply_room() == 24000
