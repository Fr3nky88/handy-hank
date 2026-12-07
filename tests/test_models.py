"""Model profiles: several endpoints, a default, per-task choice, context from the server, API keys from the env."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from handyhank import models

URL = "http://127.0.0.1:9/v1/chat/completions"


@pytest.fixture
def server():
    """Fake server: LM Studio and llama.cpp context endpoints, plus chat completions that finish at once.
    Records (method, path, headers, body) of every request."""
    seen = []
    answers = {
        "/api/v0/models/lms": {"id": "lms", "loaded_context_length": 8192, "max_context_length": 1_048_576},
        "/props": {"default_generation_settings": {"n_ctx": 4096}},
    }

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(("GET", self.path, dict(self.headers), None))
            llamacpp_off = self.path == "/props" and not self.server.llamacpp
            if self.path in answers and not llamacpp_off:
                self.reply(200, answers[self.path])
            else:
                self.reply(404, {"error": "not found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(("POST", self.path, dict(self.headers), body))
            call = {"id": "c1", "type": "function", "function": {"name": "finish", "arguments": '{"summary": "ok"}'}}
            self.reply(200, {"choices": [{"message": {"content": "", "tool_calls": [call]}}], "usage": {}})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.llamacpp = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    models.context_window.cache_clear()
    yield srv, seen, f"http://127.0.0.1:{srv.server_port}"
    models.context_window.cache_clear()
    srv.shutdown()


def test_legacy_config_is_one_small_model():
    m = models.resolve({"url": URL, "model": "m"})
    assert (m["name"], m["url"], m["model"], m["profile"]) == ("default", URL, "m", "small")
    assert (m["temperature"], m["max_tokens"], m["api_key_env"], m["context_tokens"]) == (0.2, 24000, None, None)


def test_named_models_default_and_inherited_settings():
    cfg = {
        "temperature": 0.1,
        "default_model": "fast",
        "models": {
            "fast": {"url": URL, "model": "qwen-8b", "profile": "small"},
            "strong": {"url": URL, "model": "big", "profile": "large", "api_key_env": "K", "context_tokens": 131072},
        },
    }
    assert models.resolve(cfg)["name"] == "fast"
    strong = models.resolve(cfg, "strong")
    assert (strong["model"], strong["profile"], strong["context_tokens"], strong["api_key_env"]) == (
        "big",
        "large",
        131072,
        "K",
    )
    assert strong["temperature"] == 0.1  # top-level settings are defaults for every model


def test_unknown_model_or_profile_is_an_error():
    cfg = {"models": {"fast": {"url": URL, "model": "m"}}, "default_model": "fast"}
    with pytest.raises(ValueError, match="fast"):
        models.resolve(cfg, "nope")
    with pytest.raises(ValueError, match="huge"):
        models.resolve({"url": URL, "model": "m", "profile": "huge"})


def test_profiles_set_the_guard_rails_and_the_spec_overrides_them():
    assert models.PROFILES["small"].items() >= {"max_steps": 50, "max_explore": 12, "plan_every": 8}.items()
    assert models.PROFILES["medium"].items() >= {"max_steps": 100, "max_explore": 25, "plan_every": 15}.items()
    assert models.PROFILES["large"].items() >= {"max_steps": 200, "max_explore": None, "plan_every": 30}.items()
    large = {"profile": "large"}
    assert models.limits(large, {}) == models.PROFILES["large"]
    assert models.limits(large, {"max_steps": 7, "max_explore": 3}) == {
        **models.PROFILES["large"],
        "max_steps": 7,
        "max_explore": 3,
    }


def test_a_model_entry_sets_a_profile_knob_and_the_spec_still_wins():
    """A capable hosted model can take more steps than its profile gives (the A/B of 2026-12-07: Qwen4 paused at the
    small profile's 50 steps on a feature across a large repo, both times)."""
    cfg = {"models": {"qwen": {"url": "u", "model": "q", "profile": "small", "max_steps": 100}}}
    m = models.resolve(cfg, "qwen")
    assert models.limits(m, {}) == {**models.PROFILES["small"], "max_steps": 100}
    assert models.limits(m, {"max_steps": 30})["max_steps"] == 30


def test_context_from_lmstudio_then_llamacpp_then_config_then_default(server):
    srv, _, base = server
    assert models.context_window(base + "/v1/chat/completions", "lms") == 8192  # LM Studio: loaded context
    assert models.context_window(base + "/v1/chat/completions", "other") == 4096  # llama.cpp /props
    assert models.context_window(base + "/v1/chat/completions", "lms", 100_000) == 100_000  # configured wins
    srv.llamacpp = False
    models.context_window.cache_clear()
    assert models.context_window(base + "/v1/chat/completions", "other") == 32_768
    assert models.context_window("http://127.0.0.1:9/v1/chat/completions", "x") == 32_768  # nothing listening


def test_reply_room_is_capped_at_a_quarter_of_the_context(server):
    _, _, base = server
    m = models.resolve({"url": base + "/v1/chat/completions", "model": "lms"})
    assert models.reply_room(m) == 2048
    m = models.resolve({"url": base + "/v1/chat/completions", "model": "lms", "context_tokens": 200_000})
    assert models.reply_room(m) == 24000


def test_api_key_only_from_the_environment(monkeypatch):
    m = models.resolve({"url": URL, "model": "m", "api_key_env": "HANK_TEST_KEY"})
    monkeypatch.delenv("HANK_TEST_KEY", raising=False)
    assert "Authorization" not in models.headers(m)
    monkeypatch.setenv("HANK_TEST_KEY", "s3cret")
    assert models.headers(m) == {"Content-Type": "application/json", "Authorization": "Bearer s3cret"}


def test_the_spec_picks_the_model(tmp_path, server):
    _, seen, base = server
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    spec = {"title": "pick", "repo": str(repo), "goal": "Finish.", "model": "strong", "max_steps": 3}
    (tmp_path / "spec.yml").write_text(yaml.safe_dump(spec))
    url = base + "/v1/chat/completions"
    config = {
        "sandbox": False,
        "default_model": "fast",
        "models": {
            "fast": {"url": "http://127.0.0.1:9/v1/chat/completions", "model": "unused"},
            "strong": {"url": url, "model": "big", "profile": "large", "api_key_env": "HANK_TEST_KEY"},
        },
    }
    (tmp_path / "config.yml").write_text(yaml.safe_dump(config))
    env = {
        **os.environ,
        "HANDYHANK_CONFIG": str(tmp_path / "config.yml"),
        "HANDYHANK_RUNS": str(tmp_path / "runs"),
        "HANK_TEST_KEY": "s3cret",
    }
    cmd = [sys.executable, "-m", "handyhank.cli", "run", str(tmp_path / "spec.yml")]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    posts = [s for s in seen if s[0] == "POST"]
    assert posts and posts[0][3]["model"] == "big"
    assert posts[0][2].get("Authorization") == "Bearer s3cret"
    assert posts[0][3]["max_tokens"] == 1024  # llama.cpp /props reports 4096: a quarter is kept for the reply
