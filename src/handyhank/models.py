"""Model profiles: several OpenAI-compatible endpoints, a default, per-task choice, guard-rails, context size."""

import contextlib
import functools
import ipaddress
import json
import os
import socket
import urllib.request
from urllib.parse import urlparse

STALL = {
    "stall_repeat": 4,
    "stall_error": 3,
    "stall_monologue": 3,
    "stall_pingpong": 6,
    "stall_cuts": 2,  # Hank's own: replies cut at the reply limit in a row
}  # OpenHands' defaults, but stall_cuts

PROFILES = {
    "small": {"max_steps": 50, "max_explore": 12, "plan_every": 8, "max_segments": 4, "diff_budget": 400, **STALL},
    "medium": {"max_steps": 100, "max_explore": 25, "plan_every": 15, "max_segments": 4, "diff_budget": 800, **STALL},
    "large": {"max_steps": 200, "max_explore": None, "plan_every": 30, "max_segments": 4, "diff_budget": 1600, **STALL},
}

PING = {
    "type": "function",
    "function": {
        "name": "ping",
        "description": "Ping the server to check that tool calls work.",
        "parameters": {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]},
    },
}
ASK = {"role": "user", "content": 'Call the ping tool with the word "hello".'}
REASONING = (
    "The user wants the ping tool called with the word hello, so I will call it now and wait for the answer. " * 20
)
RENDERED = 100  # prompt tokens: REASONING adds at least this many when the template renders it


def resolve(cfg, name=None):
    """One model from the config: defaults overridden by top-level settings and then by the named entry."""
    base = {k: v for k, v in cfg.items() if k not in ("models", "default_model")}
    if cfg.get("models"):
        models = cfg["models"]
        name = name or cfg.get("default_model") or next(iter(models))
        if name not in models:
            raise ValueError(f"unknown model '{name}' (configured: {', '.join(models)})")
        entry = dict(models[name])
    else:
        if name is not None and name != "default":
            raise ValueError(f"unknown model '{name}' (configured: default)")
        name = "default"
        entry = base
    m = {
        "temperature": 0.2,
        "max_tokens": 24000,
        "timeout": 1800,
        "vision": False,
        "profile": "small",
        "api_key_env": None,
        "context_tokens": None,
        "extra_body": {},
        "send_reasoning": "auto",
        "retry_waits": [5, 20, 60],
        **base,
        **entry,
        "name": name,
    }
    if m["profile"] not in PROFILES:
        raise ValueError(f"unknown profile '{m['profile']}' (configured profiles: {', '.join(PROFILES)})")
    if m["send_reasoning"] not in (True, False, "auto"):
        raise ValueError(f"send_reasoning of model '{name}' is {m['send_reasoning']!r}: use true, false or auto")
    return m


def limits(m, spec):
    """The profile's guard-rails, each overridable by the same key in the model's config entry, then in the spec."""
    return {k: spec.get(k, m.get(k, v)) for k, v in PROFILES[m["profile"]].items()}


ASSUMED = set()  # (url, model) pairs whose context size had to be assumed

CONTEXT_KEYS = ("context_length", "context_window", "max_model_len", "max_input_tokens", "top_provider.context_length")


def _auth(key_env):
    """The Authorization header for a model whose api_key_env is `key_env` (none when it is not set)."""
    if key_env and os.environ.get(key_env):
        return {"Authorization": f"Bearer {os.environ[key_env]}"}
    return {}


def _entry_context(entry):
    """The first number among CONTEXT_KEYS in a model-list entry (a dotted path walks nested dicts)."""
    for key in CONTEXT_KEYS:
        value = entry
        for part in key.split("."):
            if not isinstance(value, dict):
                break
            value = value.get(part)
        else:
            if isinstance(value, (int, float)):
                return int(value)
    return None


def served(url, model, key_env=None):
    """What the server reports about the loaded model (one table row per server, tried in order); returns
    {"context": int or None, "quantization": str or None}. Not cached."""
    base = url.split("/v1/")[0]

    def lm_studio():
        req = urllib.request.Request(f"{base}/api/v0/models/{model}", headers=_auth(key_env))
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        context = int(data["loaded_context_length"]) if data.get("loaded_context_length") is not None else None
        quant = str(data["quantization"]) if data.get("quantization") else None
        return context, quant

    def llama_cpp():
        req = urllib.request.Request(f"{base}/props", headers=_auth(key_env))
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        return int(data["default_generation_settings"]["n_ctx"]), None

    def ollama():
        req = urllib.request.Request(
            f"{base}/api/show",
            json.dumps({"model": model}).encode(),
            {"Content-Type": "application/json", **_auth(key_env)},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        context = None
        for line in str(data.get("parameters") or "").splitlines():
            parts = line.split()
            if parts and parts[0] == "num_ctx":
                with contextlib.suppress(IndexError, ValueError):
                    context = int(parts[1])
                break
        if context is None:
            for key, value in (data.get("model_info") or {}).items():
                if str(key).endswith(".context_length") and isinstance(value, (int, float)):
                    context = int(value)
                    break
        details = data.get("details") or {}
        quant = str(details["quantization_level"]) if details.get("quantization_level") else None
        return context, quant

    def vllm():
        req = urllib.request.Request(f"{base}/v1/models", headers=_auth(key_env))
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        for entry in (data or {}).get("data") or []:
            if isinstance(entry, dict) and entry.get("id") == model:
                context = _entry_context(entry)
                if context is not None:
                    return context, None
        raise ValueError("no such model")

    def litellm():
        req = urllib.request.Request(f"{base}/model/info", headers=_auth(key_env))
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        for entry in (data or {}).get("data") or []:
            if isinstance(entry, dict) and entry.get("model_name") == model:
                value = (entry.get("model_info") or {}).get("max_input_tokens")
                if isinstance(value, (int, float)):
                    return int(value), None
        raise ValueError("no such model")

    quantization = None
    for row in (lm_studio, llama_cpp, ollama, vllm, litellm):
        try:
            context, quant = row()
        except Exception:
            continue
        if quant and not quantization:
            quantization = quant
        if context is not None:
            return {"context": int(context), "quantization": quantization}
    return {"context": None, "quantization": quantization}


@functools.cache
def context_window(url, model, configured=None, key_env=None):
    """Tokens the model is loaded with: configured, else what the server reports, else 32k (assumed)."""
    if configured:
        return int(configured)
    reported = served(url, model, key_env)["context"]
    if reported is None:
        ASSUMED.add((url, model))
        return 32_768
    return int(reported)


def reply_room(m):
    """Tokens kept free for the reply: `max_tokens`, at most a quarter of the context."""
    return min(
        int(m["max_tokens"]), context_window(m["url"], m["model"], m["context_tokens"], m.get("api_key_env")) // 4
    )


REASONING_FIELDS = ("reasoning_content", "reasoning")  # where servers return the reasoning, and read it back


def reasoning_growth(m, field="reasoning_content"):
    """Prompt tokens the reasoning of an earlier turn adds: the same short history POSTed twice, without then with
    the reasoning in field; None when a request fails or an answer has no prompt_tokens."""
    call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "ping", "arguments": json.dumps({"word": "hello"})},
    }
    tool_msg = {"role": "tool", "tool_call_id": "call_1", "content": "pong"}
    prompts = []
    for with_reasoning in (False, True):
        assistant = {"role": "assistant", "content": "", "tool_calls": [call]}
        if with_reasoning:
            assistant[field] = REASONING
        body = {
            "model": m["model"],
            "temperature": m["temperature"],
            **(m["extra_body"] or {}),
            "tools": [PING],
            "max_tokens": 1,
            "messages": [ASK, assistant, tool_msg],
        }
        try:
            req = urllib.request.Request(m["url"], json.dumps(body).encode(), headers(m))
            with urllib.request.urlopen(req, timeout=m["timeout"]) as r:
                prompt = (json.load(r).get("usage") or {}).get("prompt_tokens")
        except Exception:  # refused, timed out, an HTTP error, an answer that is not a JSON object
            return None
        if not isinstance(prompt, (int, float)):
            return None
        prompts.append(prompt)
    return prompts[1] - prompts[0]


def headers(m):
    """Request headers: JSON content type, plus the API key from the environment when configured."""
    h = {"Content-Type": "application/json"}
    env = m.get("api_key_env")
    if env and os.environ.get(env):
        h["Authorization"] = f"Bearer {os.environ[env]}"
    return h


def is_local(url):
    """True when the URL's host is "localhost", or an IP address (written or resolved) that is loopback or private;
    a host that does not resolve is not local."""
    host = urlparse(url).hostname
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for text in {info[4][0] for info in infos}:
        try:
            ip = ipaddress.ip_address(text)
        except ValueError:
            return False
        if not (ip.is_loopback or ip.is_private):
            return False
    return True
