"""`hank mcp`: an MCP server on stdio (one JSON-RPC message per line) over the CLI, for agents without a shell. It
speaks the current revision (`server/discover`, the version in each request's `_meta`) and the earlier ones, which
start with `initialize`."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import call, reply

LEGACY = "2025-11-25"  # the last revision with the initialize handshake
MODERN = "2026-07-28"  # the current revision: no handshake
META = {"io.modelcontextprotocol/protocolVersion": MODERN, "io.modelcontextprotocol/clientCapabilities": {}}
TOOLS = {f"hank_{t}" for t in ("run", "brief", "status", "wait", "report", "resume", "say", "verdict", "lesson")}


@pytest.fixture
def mcp(tmp_path, fake):
    """The server, with its own config and runs directory, talking to the fake model server."""
    config = tmp_path / "config.yml"
    config.write_text(yaml.safe_dump({"url": fake[3], "model": "fake", "sandbox": False}))
    env = {**os.environ, "HANDYHANK_CONFIG": str(config), "HANDYHANK_RUNS": str(tmp_path / "runs")}
    p = subprocess.Popen(
        [sys.executable, "-m", "handyhank.cli", "mcp"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )  # fmt: skip
    yield p
    p.kill()


def send(p, message):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    p.stdin.flush()


def rpc(p, method, params=None, id=1):
    send(p, {"id": id, "method": method, **({"params": params} if params is not None else {})})
    answer = json.loads(p.stdout.readline())
    assert answer["jsonrpc"] == "2.0" and answer["id"] == id
    return answer


def tool(p, name, **arguments):
    """The text of a tool's result, and whether it is an error."""
    result = rpc(p, "tools/call", {"name": name, "arguments": arguments})["result"]
    return "".join(c["text"] for c in result["content"] if c["type"] == "text"), result.get("isError", False)


def start(p, version=LEGACY):
    info = {"name": "test", "version": "0"}
    answer = rpc(p, "initialize", {"protocolVersion": version, "capabilities": {}, "clientInfo": info})
    send(p, {"method": "notifications/initialized"})  # a notification: no answer
    return answer["result"]


def test_the_handshake_and_the_tools(mcp):
    result = start(mcp)
    assert result["protocolVersion"] == LEGACY
    assert "tools" in result["capabilities"] and result["serverInfo"]["name"] == "handyhank"
    assert rpc(mcp, "ping", id=2)["result"].get("resultType", "complete") == "complete"
    tools = rpc(mcp, "tools/list", id=3)["result"]["tools"]
    assert {t["name"] for t in tools} == TOOLS
    for t in tools:
        assert t["description"] and t["inputSchema"]["type"] == "object", t
    run = next(t for t in tools if t["name"] == "hank_run")
    assert run["inputSchema"]["required"] == ["spec"]


def test_an_unknown_version_gets_the_servers_own(mcp):
    assert start(mcp, "1999-01-01")["protocolVersion"] == LEGACY


def test_the_current_revision(mcp):
    found = rpc(mcp, "server/discover", {"_meta": META})["result"]
    assert found["resultType"] == "complete" and MODERN in found["supportedVersions"]
    assert "tools" in found["capabilities"] and found["ttlMs"] > 0 and found["cacheScope"]  # Codex needs both
    assert found["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "handyhank"
    listed = rpc(mcp, "tools/list", {"_meta": META}, id=2)["result"]
    assert listed["resultType"] == "complete" and {t["name"] for t in listed["tools"]} == TOOLS
    assert listed["ttlMs"] > 0 and listed["cacheScope"]
    params = {"_meta": META, "name": "hank_status", "arguments": {"id": "no-such-run"}}
    result = rpc(mcp, "tools/call", params, id=3)["result"]
    assert result["resultType"] == "complete" and result["isError"] is True
    old = {**META, "io.modelcontextprotocol/protocolVersion": "1900-01-01"}
    error = rpc(mcp, "tools/list", {"_meta": old}, id=4)["error"]
    assert error["code"] == -32022 and MODERN in error["data"]["supported"]
    assert error["data"]["requested"] == "1900-01-01"


def test_a_task_from_start_to_report(tmp_path, fake, spec, mcp):
    script = fake[0]
    script += [reply([call("write_file", path="hello.txt", content="hi\n")])]
    script += [reply([call("finish", summary="wrote it")])]
    start(mcp)
    text, error = tool(mcp, "hank_run", spec=Path(spec).read_text())
    assert not error, text
    rid = next(d for d in os.listdir(tmp_path / "runs") if not d.startswith("."))
    assert rid in text  # the id comes back at once; the run goes on in the background
    text, error = tool(mcp, "hank_wait", id=rid, seconds=30)
    assert not error and "status: done" in text, text
    text, error = tool(mcp, "hank_report", id=rid)
    assert not error and "wrote it" in text, text
    assert (tmp_path / "repo" / "hello.txt").read_text() == "hi\n"
    text, error = tool(mcp, "hank_verdict", id=rid, verdict="pass", note="kept")
    assert not error, text


def test_a_question_answered_through_resume(tmp_path, fake, spec, mcp):
    script = fake[0]
    script += [reply([call("ask_foreman", question="Which greeting?")])]
    start(mcp)
    tool(mcp, "hank_run", spec=Path(spec).read_text())
    rid = next(d for d in os.listdir(tmp_path / "runs") if not d.startswith("."))
    text, error = tool(mcp, "hank_wait", id=rid, seconds=30)
    assert not error and "needs_input" in text and "Which greeting?" in text, text
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    text, error = tool(mcp, "hank_resume", id=rid, answer="Write hi.")
    assert not error and rid in text, text
    text, error = tool(mcp, "hank_wait", id=rid, seconds=30)
    assert "status: done" in text, text


def test_errors(tmp_path, fake, spec, mcp):
    script = fake[0]
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    start(mcp)
    assert rpc(mcp, "no/such/method", id=2)["error"]["code"] == -32601
    unknown = rpc(mcp, "tools/call", {"name": "hank_nothing", "arguments": {}}, id=3)
    assert unknown["error"]["code"] == -32602
    text, error = tool(mcp, "hank_run", spec="title: no goal\n")
    assert error and "needs a goal" in text  # the command's own message, as a tool error the model can read
    tool(mcp, "hank_run", spec=Path(spec).read_text())
    rid = next(d for d in os.listdir(tmp_path / "runs") if not d.startswith("."))
    tool(mcp, "hank_wait", id=rid, seconds=30)
    text, error = tool(mcp, "hank_say", id=rid, text="too late")
    assert error and "not running" in text
