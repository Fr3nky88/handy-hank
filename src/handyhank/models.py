"""Model profiles: several OpenAI-compatible endpoints, a default, per-task choice, guard-rails, context size."""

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
    "small": {"max_steps": 50, "max_explore": 12, "plan_every": 8, "max_segments": 4, **STALL},
    "medium": {"max_steps": 100, "max_explore": 25, "plan_every": 15, "max_segments": 4, **STALL},
    "large": {"max_steps": 200, "max_explore": None, "plan_every": 30, "max_segments": 4, **STALL},
}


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
        "send_reasoning": False,
        "retry_waits": [5, 20, 60],
        **base,
        **entry,
        "name": name,
    }
    if m["profile"] not in PROFILES:
        raise ValueError(f"unknown profile '{m['profile']}' (configured profiles: {', '.join(PROFILES)})")
    return m


def limits(m, spec):
    """The profile's guard-rails, each overridable by the same key in the spec."""
    return {k: spec.get(k, v) for k, v in PROFILES[m["profile"]].items()}


ASSUMED = set()  # (url, model) pairs whose context size had to be assumed


@functools.cache
def context_window(url, model, configured=None):
    """Tokens the model is loaded with: configured, else LM Studio, else llama.cpp /props, else 32k."""
    if configured:
        return int(configured)
    base = url.split("/v1/")[0]
    try:
        with urllib.request.urlopen(f"{base}/api/v0/models/{model}", timeout=5) as r:
            return int(json.load(r)["loaded_context_length"])
    except Exception:
        pass
    try:
        with urllib.request.urlopen(f"{base}/props", timeout=5) as r:
            return int(json.load(r)["default_generation_settings"]["n_ctx"])
    except Exception:
        pass
    ASSUMED.add((url, model))
    return 32_768


def reply_room(m):
    """Tokens kept free for the reply: `max_tokens`, at most a quarter of the context."""
    return min(int(m["max_tokens"]), context_window(m["url"], m["model"], m["context_tokens"]) // 4)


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
