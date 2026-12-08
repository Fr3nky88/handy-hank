"""`hank doctor`: the model probed live through its OpenAI-compatible API, then the machine. Each check says how to
fix what is missing; the doctor suggests and never edits the config, and reports as unknown what it cannot learn."""

import importlib.util
import json
import os
import re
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

KNOBS = [  # the request fields tried in order by the effort check; true/false are Python True/False
    {"reasoning_effort": "none"},  # top level, as LM Studio and OpenAI take it
    {"chat_template_kwargs": {"enable_thinking": False}},
    {"think": False},  # Ollama
    {"reasoning": {"effort": "none"}},  # OpenRouter
]
LEVELS_RE = re.compile(r"reasoning_effort\s+(?:not\s+)?in\s*[(\[]([^)\]]*)[)\]]")  # the levels a template takes
DEFAULT_RE = re.compile(r"else\s+['\"]([^'\"]+)['\"]")  # the level a template uses when none is given
REASONING = (
    "The user wants the ping tool called with the word hello, so I will call it now and wait for the answer. " * 20
)
IMAGE = (
    "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAJ0lEQVR42u3NsQkAA"
    "AjAsP7/tF7hIASyp6lTCQQCgUAgEAgEgi/BAjLD/C5w/SM9AAAAAElFTkSuQmCC"
)


def check(name, status, detail, fix=None, value=None):
    return {"name": name, "status": status, "detail": detail, "fix": fix, "value": value}


def _post(m, body):
    """POST a chat body to the model (headers from models.headers(m), the model's timeout, no retry); return
    (the parsed answer or None, what went wrong as a short reason, the HTTP error code or None). The answer is kept
    only when it is a chat completion (choices[0].message exists)."""
    try:
        req = urllib.request.Request(m["url"], json.dumps(body).encode(), models.headers(m))
        with urllib.request.urlopen(req, timeout=m["timeout"]) as r:
            text = r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        answer = e.read().decode(errors="replace")
        return None, f"answered HTTP {e.code}: {answer[:200]}", e.code
    except Exception as e:  # refused, timed out
        return None, f"does not answer: {getattr(e, 'reason', e)}", None
    try:
        data = json.loads(text)
        dict(data["choices"][0]["message"])  # kept only when it is a chat completion
    except (ValueError, KeyError, IndexError, TypeError):
        return None, f"answered, but not with a chat completion: {text[:200]}", None
    return data, None, None


def _probe(m):
    """One chat request with the ping tool, no retry; returns (the body sent, its answer or None, the seconds it took,
    the check "model")."""
    url = m["url"]
    start = time.time()
    body = {
        "model": m["model"],
        "messages": [{"role": "user", "content": 'Call the ping tool with the word "hello".'}],
        "tools": [PING],
        "temperature": m["temperature"],
        "max_tokens": m["max_tokens"],
        **(m["extra_body"] or {}),
    }
    data, error, code = _post(m, body)
    seconds = time.time() - start
    if data is None:
        fix = f"check url, model and api_key_env in {USER_CONFIG_PATH}"
        if error.startswith("does not answer"):  # refused or timed out
            fix = f"start the model server and load {m['model']}, or correct url and model in {USER_CONFIG_PATH}"
        return body, None, seconds, check("model", "fail", f"{url} {error}", fix)
    detail = f"{m['name']} ({m['model']}) at {url} answers in {seconds:.1f}s"
    served = str(data.get("model") or m["model"])
    if not (served.startswith(m["model"]) or m["model"].startswith(served)):  # LM Studio: its loaded model answers
        fix = f"set model to {served} in {USER_CONFIG_PATH}, or load {m['model']}"
        return body, data, seconds, check("model", "warn", f"{detail}, but {served} answered", fix, url)
    return body, data, seconds, check("model", "ok", detail, None, url)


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


def _carries_token(chunk):
    """A chunk carries a token when its choices[0].delta has a non-empty content, reasoning_content or reasoning, or
    tool_calls; anything else carries none."""
    try:
        delta = chunk["choices"][0]["delta"]
        return any(str(delta.get(k) or "").strip() for k in ("content", "reasoning_content", "reasoning")) or bool(
            delta.get("tool_calls")
        )
    except (KeyError, IndexError, TypeError, AttributeError):
        return False


def _speed(m, body):
    """One streamed POST of the probe's body (stream on, usage asked for); returns the speed check.

    The clock starts just before the request; the first token is when the first chunk carrying one arrives,
    and the end is when the stream ends."""
    if body is None:  # no reply from the model: no request is sent
        return check("speed", "unknown", "no reply from the model")
    start = time.time()
    first = end = None
    tokens = 0
    last_usage = None
    try:
        req = urllib.request.Request(
            m["url"],
            json.dumps({**body, "stream": True, "stream_options": {"include_usage": True}}).encode(),
            models.headers(m),
        )
        with urllib.request.urlopen(req, timeout=m["timeout"]) as r:
            for raw in r:
                line = raw.decode(errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                try:
                    chunk = json.loads(line[5:].strip())
                except ValueError:  # "data: [DONE]" and lines that are not JSON carry none
                    continue
                if isinstance(chunk, dict) and chunk.get("usage") is not None:
                    last_usage = chunk["usage"]
                if _carries_token(chunk):
                    tokens += 1
                    if first is None:
                        first = time.time() - start
        end = time.time() - start
    except Exception:  # an HTTP error, no answer, a dropped connection
        return check("speed", "unknown", "the server does not stream")
    if first is None:  # no chunk that carried a token (a plain JSON answer does not stream)
        return check("speed", "unknown", "the server does not stream")
    completion = last_usage.get("completion_tokens") if isinstance(last_usage, dict) else None
    n = int(completion) if isinstance(completion, (int, float)) and not isinstance(completion, bool) else tokens
    value = {"tokens_per_s": round(n / max(end - first, 0.001), 1), "first_token_s": round(first, 2)}
    detail = f"{value['tokens_per_s']} tokens/s, first token in {value['first_token_s']}s ({n} tokens streamed)"
    return check("speed", "ok", detail, None, value)


def _template_levels(m):
    """The reasoning levels the server's chat template takes and its default; None when it reports no template."""
    try:
        req = urllib.request.Request(m["url"].split("/v1/")[0] + "/props", headers=models.headers(m))
        with urllib.request.urlopen(req, timeout=5) as r:
            answer = json.loads(r.read().decode(errors="replace"))
        template = answer["chat_template"]
    except Exception:  # no /props, no answer, no template
        return None
    if not isinstance(template, str):
        return None
    match = LEVELS_RE.search(template)
    if match is None:
        return None
    levels = re.findall(r"['\"]([^'\"]+)['\"]", match[1])
    if not levels:
        return None
    default = None
    for line in template.splitlines():
        found = DEFAULT_RE.search(line)
        if "reasoning_effort" in line and found and found[1] in levels:
            default = found[1]
            break
    return levels, default


def _effort(m, body, data, reasoning_value):
    if data is None:
        return check("effort", "unknown", "no reply from the model")
    levels = _template_levels(m)
    if levels is not None:  # the template takes the levels itself: no request is sent
        levels, default = levels
        extra = m["extra_body"] or {}
        kwargs = extra.get("chat_template_kwargs")
        chosen = (kwargs.get("reasoning_effort") if isinstance(kwargs, dict) else None) or extra.get("reasoning_effort")
        detail = f"the chat template takes reasoning_effort {', '.join(levels)}"
        if default:
            detail += f" (default {default})"
        if chosen:
            detail += f"; extra_body sets {chosen}"
        fix = (
            f"to choose how much the model thinks, add this to its extra_body in {USER_CONFIG_PATH}: "
            f'{{"chat_template_kwargs": {{"reasoning_effort": "<level>"}}}}, with one of those levels'
        )
        return check(
            "effort", "ok", detail, None if chosen else fix, {"levels": levels, "default": default, "set": chosen}
        )
    choice = data["choices"][0]
    usage = data.get("usage") or {}
    completion = usage.get("completion_tokens")
    if reasoning_value is None:
        return check("effort", "unknown", "the probe saw no reasoning")
    if not isinstance(completion, (int, float)):
        return check("effort", "unknown", "the server does not report usage")
    if choice.get("finish_reason") == "length":
        return check("effort", "unknown", "the probe's reply was cut at max_tokens")
    cap = max(1, completion // 2)
    for field in KNOBS:
        try_body = {**body, **field, "max_tokens": cap}
        answer, _, _ = _post(m, try_body)
        if answer is None:
            continue
        a_choice = answer["choices"][0]
        if not (a_choice.get("message") or {}).get("tool_calls"):
            continue
        if a_choice.get("finish_reason") == "length":
            continue
        detail = f"{json.dumps(field)} at least halves the reasoning (the probe took {completion} completion tokens)"
        fix = f"to make the model think less, add this to its extra_body in {USER_CONFIG_PATH}: {json.dumps(field)}"
        return check("effort", "ok", detail, fix, field)
    tried = ", ".join(next(iter(k)) for k in KNOBS)
    return check(
        "effort",
        "ok",
        f"no request field halves the reasoning (tried {tried})",
        "see https://github.com/Fr3nky88/handy-hank/blob/main/docs/MODEL-SERVER.md for what else shortens it",
    )


def _send_reasoning(m, body, reasoning_value):
    """Does the chat template render the reasoning Hank sends back? Two POSTs of the same short history, first without
    the reasoning, then with it; growth in prompt tokens says whether the template keeps it."""
    if reasoning_value != "reasoning_content":
        return check(
            "send_reasoning",
            "unknown",
            "the probe saw no reasoning_content (the only reasoning Hank sends back)",
        )
    call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "ping", "arguments": json.dumps({"word": "hello"})},
    }
    user = body["messages"][0]
    tool_msg = {"role": "tool", "tool_call_id": "call_1", "content": "pong"}
    prompts = []
    for with_reasoning in (False, True):
        assistant = {"role": "assistant", "content": "", "tool_calls": [call]}
        if with_reasoning:
            assistant["reasoning_content"] = REASONING
        answer, _, _ = _post(
            m,
            {
                "model": m["model"],
                "temperature": m["temperature"],
                **(m["extra_body"] or {}),
                "tools": [PING],
                "max_tokens": 1,
                "messages": [user, assistant, tool_msg],
            },
        )
        prompt = (answer.get("usage") or {}).get("prompt_tokens") if answer else None
        if not isinstance(prompt, (int, float)):
            return check("send_reasoning", "unknown", "no prompt_tokens in the server's answers")
        prompts.append(prompt)
    growth = prompts[1] - prompts[0]
    if growth >= 100:
        detail = f"the chat template renders the reasoning of earlier turns (+{growth} prompt tokens)"
        if m["send_reasoning"]:
            return check("send_reasoning", "ok", detail, None, True)
        fix = (
            f"set send_reasoning: true for this model in {USER_CONFIG_PATH}: the model then sees its earlier reasoning"
        )
        return check("send_reasoning", "warn", detail, fix, True)
    detail = f"the chat template drops the reasoning of earlier turns (+{growth} prompt tokens)"
    if m["send_reasoning"]:
        fix = f"set send_reasoning: false for this model in {USER_CONFIG_PATH}: its chat template drops the reasoning"
        return check("send_reasoning", "warn", detail, fix, False)
    return check("send_reasoning", "ok", detail, None, False)


def _vision(m):
    """Does the server accept an image? One POST with a small inline PNG; accepted when it answers with a chat
    completion."""
    body = {
        "model": m["model"],
        "temperature": m["temperature"],
        **(m["extra_body"] or {}),
        "max_tokens": 1,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "What colour is this image? Answer in one word."},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{IMAGE}"}},
                ],
            }
        ],
    }
    data, error, code = _post(m, body)
    if data is not None:  # accepted
        if m["vision"]:
            return check("vision", "ok", "the server accepts images", None, True)
        fix = f"set vision: true for this model in {USER_CONFIG_PATH}, so Hank shows it images"
        return check("vision", "warn", "the server accepts images, but vision is off in the config", fix, True)
    if code is not None:  # rejected by an HTTP error
        detail = f"the server rejects images: {error.removeprefix('answered ')}"
        if m["vision"]:
            fix = (
                f"load the model with its vision projector (mmproj), or set vision: false for this model in "
                f"{USER_CONFIG_PATH}"
            )
            return check("vision", "fail", detail, fix, False)
        return check("vision", "ok", "the server rejects images, and vision is off in the config", None, False)
    return check("vision", "unknown", f"no answer to the image request: {error}")


def _context(m, answered, reported):
    """From context_tokens in the config (checked against what the server reports), else from the server after
    the probe, else unknown."""
    size = m["context_tokens"]
    if not size and not answered:
        return check("context", "unknown", "no reply from the model")
    served_size = (reported or {}).get("context")
    if size:
        detail = f"{size} tokens, from context_tokens in the config"
        if served_size is not None and int(served_size) < int(size):
            fix = f"set context_tokens to {served_size} or less, or load the model with a larger context"
            detail = f"{size} tokens in context_tokens, but the server holds {served_size}"
            return check("context", "warn", detail, fix, int(size))
        size = int(size)
        if size < 32768:
            return check("context", "warn", detail, "load the model with a context of 32768 tokens or more", size)
        return check("context", "ok", detail, None, size)
    if served_size is None:
        fix = "set context_tokens in the config to the size the model is loaded with"
        return check("context", "unknown", "unknown: the server does not report it; Hank assumes 32768 tokens", fix)
    detail = f"{served_size} tokens, reported by the server"
    if int(served_size) < 32768:
        fix = "load the model with a context of 32768 tokens or more"
        return check("context", "warn", detail, fix, int(served_size))
    return check("context", "ok", detail, None, int(served_size))


def _quantization(reported):
    """The quantization the server reports (never guessed from the model's name)."""
    if reported is None:
        return check("quantization", "unknown", "no reply from the model")
    name = reported.get("quantization")
    if not name:
        return check("quantization", "unknown", "the server does not report it")
    bits = re.search(r"\d+", name)  # the first number: Q4_K_M 4, IQ3_S 3, F16 16, MXFP4 4
    if bits is None:
        return check("quantization", "unknown", f"{name}: its bits are not known", None, name)
    if int(bits[0]) < 4:
        fix = "if the model loops or makes odd mistakes, try a quantization of 4 bits or more, such as Q4_K_M"
        return check("quantization", "warn", f"{name}: under 4 bits, more prone to loops and mistakes", fix, name)
    return check("quantization", "ok", str(name), None, name)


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


def model_checks(m):
    """The model's checks (one probe, then its own settings); every check names the model in "model"."""

    def tag(c):
        return {**c, "model": m["name"]}

    body, data, seconds, model = _probe(m)
    yield tag(model)
    if data is None:
        yield tag(check("tool_calls", "unknown", "no reply from the model"))
        yield tag(check("reasoning", "unknown", "no reply from the model"))
        yield tag(_speed(m, None))
        yield tag(_effort(m, body, None, None))
        yield tag(check("send_reasoning", "unknown", "no reply from the model"))
        yield tag(check("vision", "unknown", "no reply from the model"))
        served = None
    else:
        message = data["choices"][0]["message"]
        yield tag(_tool_calls(message))
        reasoning = _reasoning(message)
        yield tag(reasoning)
        yield tag(_speed(m, body))
        yield tag(_effort(m, body, data, reasoning["value"]))
        yield tag(_send_reasoning(m, body, reasoning["value"]))
        yield tag(_vision(m))
        served = models.served(m["url"], m["model"], m.get("api_key_env"))
    yield tag(_context(m, data is not None, served))
    yield tag(_quantization(served))


def machine_checks():
    """The machine's checks; every check names no model ("model" is None)."""

    def tag(c):
        return {**c, "model": None}

    yield tag(_sandbox())
    yield tag(_path())
    for name in TOOLS:
        yield tag(_tool(name))
    yield tag(_playwright())
    yield tag(_pillow())
    yield tag(_web_search())
