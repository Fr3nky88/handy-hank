"""`hank mcp`: an MCP server on stdio over the CLI, for agents that call tools rather than shell commands.

One JSON-RPC message per line. It speaks the current revision (2026-07-28: `server/discover`, the version in each
request's `_meta`) and the earlier ones, which start with `initialize`.
"""

import json
import os
import subprocess
import sys
import time

from . import __version__
from .config import RUNS_DIR

CURRENT, LEGACY = "2026-07-28", ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
SUPPORTED = [CURRENT, LEGACY[0]]
INFO = {"name": "handyhank", "version": __version__}
CAPABILITIES = {"tools": {}}
CACHE = {"ttlMs": 3_600_000, "cacheScope": "public"}  # 2026-07-28: how long a client may keep it (Codex needs it)
ID = {"id": {"type": "string", "description": "the run id that hank_run returned"}}


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.error = {"code": code, "message": message, **({"data": data} if data else {})}


def tool(description, properties=None, required=()):
    schema = {"type": "object", "properties": properties or {}, "required": list(required)}
    return {"description": description, "inputSchema": schema}


TOOLS = {
    "hank_run": tool(
        "Start a task for Hank, the local worker; returns its run id at once. Follow it with hank_wait.",
        {"spec": {"type": "string", "description": "the task spec in YAML: title, repo, goal, checks..."}},
        ["spec"],
    ),
    "hank_brief": tool(
        "Ask Hank to read a project and answer a question with a map of the code it involves (files, functions, "
        "line numbers); returns the run id at once. Follow it with hank_wait, then hank_report.",
        {
            "question": {"type": "string", "description": "the question about the project"},
            "repo": {"type": "string", "description": "the folder to read (default: the current folder)"},
        },
        ["question"],
    ),
    "hank_status": tool("A run's state now: status, steps, tokens, last steps, its question if paused.", ID, ["id"]),
    "hank_wait": tool(
        "Wait while the run works, at most `seconds`, then return its status (done, needs_input with a question...).",
        {**ID, "seconds": {"type": "integer", "description": "the most to wait (default 50)"}},
        ["id"],
    ),
    "hank_report": tool("The report of a run that ended or paused: summary, checks, changed files.", ID, ["id"]),
    "hank_resume": tool(
        "Answer a paused run (its question, or how to go on), or reopen a finished one with what the review found; "
        "it goes on in the background.",
        {**ID, "answer": {"type": "string"}},
        ["id", "answer"],
    ),
    "hank_say": tool(
        "Queue a note for a running task, or stop it (stop: true) into a resumable pause.",
        {**ID, "text": {"type": "string"}, "stop": {"type": "boolean"}},
        ["id"],
    ),
    "hank_verdict": tool(
        "Record your review of a finished run: pass (kept as it is) or fail (fixed or redone).",
        {**ID, "verdict": {"type": "string", "enum": ["pass", "fail"]}, "note": {"type": "string"}},
        ["id", "verdict"],
    ),
    "hank_lesson": tool(
        "Teach Hank one fact for the next runs, under a topic (general, python, video...).",
        {"topic": {"type": "string"}, "text": {"type": "string"}},
        ["topic", "text"],
    ),
}


def hank(*args):
    """Run the CLI; its output, and whether it failed (3 is a pause, not an error)."""
    r = subprocess.run([sys.executable, "-m", "handyhank.cli", *args], capture_output=True, text=True)
    return (r.stdout + r.stderr).strip(), r.returncode not in (0, 3)


def wait(rid, seconds=50):
    path = os.path.join(RUNS_DIR, rid, "state.json")
    end = time.time() + int(seconds)
    while time.time() < end:
        try:
            with open(path) as f:
                if json.load(f)["status"] != "running":
                    break
        except (OSError, ValueError):  # no such run (the status says so), or caught while being written
            pass
        time.sleep(1)
    return hank("status", rid)


def run(spec):
    folder = os.path.join(RUNS_DIR, ".specs")  # never in the work folder
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, time.strftime("%Y%m%d-%H%M%S-") + f"{time.time_ns() % 10**9}.yml")
    with open(path, "w") as f:
        f.write(spec)
    return hank("run", "--background", path)


def brief(question, repo=None):
    return hank("brief", "--background", question, *(["--repo", repo] if repo else []))


def call(name, a):
    if name == "hank_run":
        return run(a["spec"])
    if name == "hank_brief":
        return brief(a["question"], a.get("repo"))
    if name == "hank_wait":
        return wait(a["id"], a.get("seconds", 50))
    if name == "hank_resume":
        return hank("resume", "--background", a["id"], a["answer"])
    if name == "hank_say":
        return hank("say", a["id"], *([a["text"]] if a.get("text") else []), *(["--stop"] if a.get("stop") else []))
    if name == "hank_verdict":
        return hank("verdict", a["id"], a["verdict"], a.get("note", ""))
    if name == "hank_lesson":
        return hank("lesson", a["topic"], a["text"])
    return hank(name.removeprefix("hank_"), a["id"])  # status, report


def answer(method, params):
    """The result of a request, or raise (code, message, data) for an error."""
    version = (params.get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion")
    if version and version not in SUPPORTED:
        raise RpcError(-32022, "Unsupported protocol version", {"supported": SUPPORTED, "requested": version})
    if method == "server/discover":
        meta = {"io.modelcontextprotocol/serverInfo": INFO}
        return {"supportedVersions": SUPPORTED, "capabilities": CAPABILITIES, "_meta": meta, **CACHE}
    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in LEGACY else LEGACY[0]
        return {"protocolVersion": version, "capabilities": CAPABILITIES, "serverInfo": INFO}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, **t} for n, t in TOOLS.items()], **CACHE}
    if method == "tools/call":
        if params.get("name") not in TOOLS:
            raise RpcError(-32602, f"Unknown tool: {params.get('name')}")
        try:
            text, error = call(params["name"], params.get("arguments") or {})
        except KeyError as e:
            raise RpcError(-32602, f"Missing argument: {e}") from None
        return {"content": [{"type": "text", "text": text}], "isError": error}
    raise RpcError(-32601, f"Method not found: {method}")


def serve():
    """Answer requests until stdin closes; notifications get no answer, and nothing else goes to stdout."""
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            out = {"id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if "id" not in msg:
                continue
            try:
                result = answer(msg.get("method"), msg.get("params") or {})
                out = {"id": msg["id"], "result": {"resultType": "complete", **result}}
            except RpcError as e:
                out = {"id": msg["id"], "error": e.error}
        print(json.dumps({"jsonrpc": "2.0", **out}), flush=True)
