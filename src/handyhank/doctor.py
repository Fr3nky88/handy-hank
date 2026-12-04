"""`hank doctor`: the model probed live through its OpenAI-compatible API, then the machine. Each check says how to
fix what is missing; the doctor suggests and never edits the config, and reports as unknown what it cannot learn."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from . import models, sandbox, tools
from .config import CFG, USER_CONFIG_PATH

PING = {
    "type": "function",
    "function": {
        "name": "ping",
        "description": "Ping the server to check that tool calls work.",
        "parameters": {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]},
    },
}
TOOLS = {  # name: (what needs it, how to install it)
    "ffmpeg": ("video tasks", "install ffmpeg: sudo apt install ffmpeg (Debian, Ubuntu), brew install ffmpeg (macOS)"),
    "openscad": (
        "3D tasks",
        "install OpenSCAD: sudo apt install openscad (Debian, Ubuntu), brew install --cask openscad (macOS)",
    ),
    "node": ("the browser tool", "install Node.js from https://nodejs.org or your package manager"),
}


def check(name, status, detail, fix=None, value=None):
    return {"name": name, "status": status, "detail": detail, "fix": fix, "value": value}


def _probe(m):
    """One chat request with the ping tool, no retry: (the answer's message or None, the check "model")."""
    url, start = m["url"], time.time()
    body = {
        "model": m["model"],
        "messages": [{"role": "user", "content": 'Call the ping tool with the word "hello".'}],
        "tools": [PING],
        "temperature": m["temperature"],
        "max_tokens": m["max_tokens"],
        **(m["extra_body"] or {}),
    }
    fix = f"check url, model and api_key_env in {USER_CONFIG_PATH}"
    try:
        req = urllib.request.Request(url, json.dumps(body).encode(), models.headers(m))
        with urllib.request.urlopen(req, timeout=m["timeout"]) as r:
            text = r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        answer = e.read().decode(errors="replace")
        return None, check("model", "fail", f"{url} answered HTTP {e.code}: {answer[:200]}", fix)
    except Exception as e:  # refused, timed out
        where = f"start the model server and load {m['model']}, or correct url and model in {USER_CONFIG_PATH}"
        return None, check("model", "fail", f"{url} does not answer: {getattr(e, 'reason', e)}", where)
    try:
        data = json.loads(text)
        message = dict(data["choices"][0]["message"])
    except (ValueError, KeyError, IndexError, TypeError):
        return None, check("model", "fail", f"{url} answered, but not with a chat completion: {text[:200]}", fix)
    detail = f"{m['name']} ({m['model']}) at {url} answers in {time.time() - start:.1f}s"
    served = str(data.get("model") or m["model"])
    if not (served.startswith(m["model"]) or m["model"].startswith(served)):  # LM Studio: its loaded model answers
        fix = f"set model to {served} in {USER_CONFIG_PATH}, or load {m['model']}"
        return message, check("model", "warn", f"{detail}, but {served} answered", fix, url)
    return message, check("model", "ok", detail, None, url)


def _tool_calls(message):
    calls = message.get("tool_calls")
    if calls:
        first = calls[0] if isinstance(calls, list) and isinstance(calls[0], dict) else {}
        return check("tool_calls", "ok", f"the model called {(first.get('function') or {}).get('name')}", None, True)
    content = str(message.get("content") or "")
    if "ping" in content and "hello" in content:
        detail = "the model wrote the call as text in the content: the server did not turn it into a tool call"
    else:
        detail = "the model answered without calling the tool"
    fix = (
        "use a model and a chat template with tool calls, and turn on the server's tool-call parsing "
        "(llama.cpp: --jinja; vLLM: --enable-auto-tool-choice and --tool-call-parser)"
    )
    return check("tool_calls", "fail", detail, fix, False)


def _reasoning(message):
    for field in ("reasoning_content", "reasoning"):
        if str(message.get(field) or "").strip():
            return check("reasoning", "ok", f"apart from the answer, in {field}", None, field)
    if "</think>" in str(message.get("content") or ""):  # a template may open <think> itself: look for the close
        detail = "inside the content (<think>...</think>): it stays in the conversation and fills the context"
        fix = (
            "set the server to return the reasoning apart from the content "
            "(its reasoning parser or reasoning format option)"
        )
        return check("reasoning", "warn", detail, fix, "content")
    return check("reasoning", "unknown", "none in the reply: the model did not reason, or the server dropped it")


def _context(m, answered):
    """From context_tokens in the config, else from the server after the probe (LM Studio reports the size of a
    loaded model only, and the probe loads it), else unknown."""
    size = m["context_tokens"]
    detail = f"{size} tokens, from context_tokens in the config"
    if not size and not answered:
        return check("context", "unknown", "no reply from the model")
    if not size:
        size = models.context_window(m["url"], m["model"])
        if (m["url"], m["model"]) in models.ASSUMED:  # no endpoint answered: not 32768, unknown
            fix = "set context_tokens in the config to the size the model is loaded with"
            return check("context", "unknown", "unknown: the server does not report it; Hank assumes 32768 tokens", fix)
        detail = f"{size} tokens, reported by the server"
    size = int(size)
    if size < 32768:
        return check("context", "warn", detail, "load the model with a context of 32768 tokens or more", size)
    return check("context", "ok", detail, None, size)


def _sandbox():
    if not CFG.get("sandbox", True):
        detail = "off (sandbox: false in the config): the task's commands run with your rights"
        return check("sandbox", "warn", detail, "set sandbox: true in the config")
    if sys.platform == "darwin":
        path = "/usr/bin/sandbox-exec"
        if os.path.exists(path):
            return check("sandbox", "ok", "sandbox-exec", None, path)
        fix = "sandbox-exec comes with macOS: restore it, or set sandbox: false in the config"
        return check("sandbox", "fail", f"{path} not found", fix)
    if sys.platform != "linux":
        fix = "run Hank in WSL, or set sandbox: false in the config"
        return check("sandbox", "fail", f"no sandbox on {sys.platform}", fix)
    bwrap = shutil.which("bwrap")
    if not bwrap:
        fix = "install bubblewrap: sudo apt install bubblewrap (Debian, Ubuntu), sudo dnf install bubblewrap (Fedora)"
        return check("sandbox", "fail", "bubblewrap (bwrap) not found", fix)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            r = subprocess.run(sandbox.build_argv("true", tmp, tmp), capture_output=True, text=True, timeout=30)
            lines = r.stderr.strip().splitlines() or [f"exit code {r.returncode}"]
            reason = lines[-1] if r.returncode else ""
        except (OSError, subprocess.TimeoutExpired) as e:
            reason = str(e)
    if not reason:
        return check("sandbox", "ok", "bubblewrap starts a sandbox", None, bwrap)
    fix = (
        "bubblewrap needs unprivileged user namespaces, which Ubuntu restricts: "
        "sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0"
    )
    return check("sandbox", "fail", f"bwrap cannot start a sandbox here: {reason}", fix, bwrap)


def _path():
    """On Linux the sandbox mounts the run's own tmp on /tmp, which hides the folders of PATH under it."""
    on = CFG.get("sandbox", True) and sys.platform == "linux"
    hidden = [d for d in os.environ.get("PATH", "").split(os.pathsep) if on and (d == "/tmp" or d.startswith("/tmp/"))]
    if hidden:
        detail = f"the sandbox hides these folders of PATH: {', '.join(hidden)}"
        return check("path", "warn", detail, "install those tools outside /tmp", hidden)
    return check("path", "ok", "no folder of PATH is hidden by the sandbox", None, [])


def _tool(name):
    path = shutil.which(name)
    if path:
        return check(name, "ok", path, None, path)
    needed, fix = TOOLS[name]
    return check(name, "warn", f"not found (needed by {needed})", fix)


def _playwright():
    folder = tools.find_playwright()
    if folder:
        return check("playwright-core", "ok", folder, None, folder)
    fix = (
        "run npx playwright install chromium once (Hank finds playwright-core in npm's cache), "
        "or set HANDYHANK_PLAYWRIGHT_CORE to a playwright-core folder"
    )
    return check("playwright-core", "warn", "not found (needed by the browser tool)", fix)


def _pillow():
    if importlib.util.find_spec("PIL"):
        return check("pillow", "ok", "installed: view_image combines and scales images", None, True)
    fix = (
        "install Hank with its images extra: pipx install --force 'handyhank[images]' "
        "(or pip install 'handyhank[images]')"
    )
    return check("pillow", "warn", "not installed: view_image shows only the first image, unscaled", fix, False)


def _web_search():
    ws = CFG.get("web_search") or {}
    backend = ws.get("backend", "foreman")
    if backend == "foreman":
        return check("web_search", "ok", "the foreman searches when a task asks", None, backend)
    if backend != "searxng":
        return check("web_search", "unknown", f"backend {backend}: not checked", None, backend)
    url = (ws.get("url") or "").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/search?q=hank&format=json", timeout=10) as r:
            json.load(r)
    except Exception as e:  # no url, refused, an HTTP error such as 403, not JSON
        reason = "not JSON" if isinstance(e, json.JSONDecodeError) else e
        fix = "start SearXNG, and allow its json format in its settings.yml (search: formats: [html, json])"
        return check("web_search", "fail", f"SearXNG at {url or '(no url)'} does not answer: {reason}", fix, backend)
    return check("web_search", "ok", f"SearXNG at {url} answers", None, backend)


def checks(m):
    """Each check as soon as it is done: the model's (one probe), then the machine's."""
    message, model = _probe(m)
    yield model
    if message is None:
        yield check("tool_calls", "unknown", "no reply from the model")
        yield check("reasoning", "unknown", "no reply from the model")
    else:
        yield _tool_calls(message)
        yield _reasoning(message)
    yield _context(m, message is not None)
    yield _sandbox()
    yield _path()
    for name in TOOLS:
        yield _tool(name)
    yield _playwright()
    yield _pillow()
    yield _web_search()
