"""Routers and hosted providers (OpenRouter, LiteLLM's proxy, Groq, Together): the context from their model list,
asked with the model's key, and the cost and cached tokens they report, per run."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import call, hank, reply, run_id
from test_stats import hank as stats_cli
from test_stats import write_run

from handyhank import models

KEY = "sekret-123"
PAGES = {
    "/api/v1/models": {  # OpenRouter's shape (and Together's); Groq names the field context_window
        "data": [
            {"id": "qwen/qwen4-35b-a3b", "context_length": 1048576, "top_provider": {"context_length": 1048576}},
            {"id": "groq/model", "context_window": 131072},
        ]
    },
    "/v1/models": {"data": [{"id": "local-qwen", "object": "model"}]},  # LiteLLM's proxy: ids only
    "/model/info": {"data": [{"model_name": "local-qwen", "model_info": {"max_input_tokens": 40000}}]},
}


@pytest.fixture
def router():
    """A server that answers the pages above only with the right key, and 404 to anything else."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in PAGES:
                self.send_response(404)
                self.end_headers()
                return
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                self.send_response(401)
                self.end_headers()
                return
            body = json.dumps(PAGES[self.path]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # Ollama's /api/show and the like: not here
            self.send_response(404)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_context_from_the_routers_model_list_with_the_key(router, monkeypatch):
    monkeypatch.setenv("ROUTER_KEY", KEY)
    url = router + "/api/v1/chat/completions"  # OpenRouter's path: the list is at /api/v1/models
    assert models.served(url, "qwen/qwen4-35b-a3b", "ROUTER_KEY")["context"] == 1048576
    assert models.served(url, "groq/model", "ROUTER_KEY")["context"] == 131072
    assert models.served(url, "not/listed", "ROUTER_KEY")["context"] is None
    assert models.context_window(url, "qwen/qwen4-35b-a3b", None, "ROUTER_KEY") == 1048576


def test_without_the_key_the_context_is_unknown(router, monkeypatch):
    monkeypatch.delenv("ROUTER_KEY", raising=False)
    url = router + "/api/v1/chat/completions"
    assert models.served(url, "qwen/qwen4-35b-a3b")["context"] is None
    assert models.served(url, "qwen/qwen4-35b-a3b", "ROUTER_KEY")["context"] is None  # named but not set


def test_litellm_proxy_context_from_model_info(router, monkeypatch):
    monkeypatch.setenv("ROUTER_KEY", KEY)
    url = router + "/v1/chat/completions"
    assert models.served(url, "local-qwen", "ROUTER_KEY")["context"] == 40000  # /v1/models has no size: go on


def test_the_model_config_passes_its_key(router, monkeypatch):
    monkeypatch.setenv("ROUTER_KEY", KEY)
    m = {"url": router + "/api/v1/chat/completions", "model": "groq/model", "context_tokens": None,
         "max_tokens": 64000, "api_key_env": "ROUTER_KEY"}  # fmt: skip
    assert models.reply_room(m) == 131072 // 4


def test_stats_give_the_cost_and_the_cached_tokens(tmp_path):
    tokens = {"prompt": 3000, "completion": 300, "requests": 2, "cost": 0.0024, "cached": 1000}
    write_run(tmp_path, "20261206-100000-hosted", {"model": "q", "status": "done", "step": 2, "tokens": tokens}, [])
    tokens = {"prompt": 3000, "completion": 300, "requests": 2}
    write_run(tmp_path, "20261206-110000-local", {"model": "l", "status": "done", "step": 2, "tokens": tokens}, [])
    rows = {r["id"]: r for r in map(json.loads, stats_cli(tmp_path, "stats", "--json").stdout.splitlines())}
    hosted, local = rows["20261206-100000-hosted"], rows["20261206-110000-local"]
    assert (hosted["cost"], hosted["cached_tokens"]) == (0.0024, 1000)
    assert (local["cost"], local["cached_tokens"]) == (None, 0)


def priced(calls, cost, cached):
    r = reply(calls)
    r["usage"].update(cost=cost, prompt_tokens_details={"cached_tokens": cached})  # as OpenRouter answers
    return r


def test_a_run_adds_up_what_the_server_reports(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [
        priced([call("write_file", path="hello.txt", content="hi\n")], 0.0012, 40),
        priced([call("finish", summary="done")], 0.0013, 60),
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    st = json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())
    assert st["tokens"]["cost"] == pytest.approx(0.0025) and st["tokens"]["cached"] == 100
    assert "$0.0025" in r.stdout  # the report's line of the model's requests names the cost
