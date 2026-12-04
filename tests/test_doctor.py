"""`hank doctor` (issue #2): the model probed live through the OpenAI-compatible API (does the server answer, does
the model call tools, where does its reasoning come back, how large is its context), then the machine (the sandbox,
the tools some tasks need, the web search backend), each with how to fix what is missing. It suggests and never edits
the config; what it cannot learn it reports as unknown."""

import importlib.util
import json
import os
import sys

import pytest
import yaml
from conftest import PAGES, call, hank, reply

DEAD = "http://127.0.0.1:1/v1/chat/completions"  # nothing listens there: the model server is down
STATUSES = {"ok", "warn", "fail", "unknown"}
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="bubblewrap is the sandbox on Linux")
SANDBOX_ON = {"url": DEAD, "model": "fake", "sandbox": True}


def ping(content="", **fields):
    """A reply that calls the probe's tool, with more fields in its message (such as reasoning_content)."""
    answer = reply([call("ping", word="hello")], content=content)
    answer["choices"][0]["message"].update(fields)
    return answer


def doctor(tmp_path, url, *names, args=(), config=None):
    """`hank doctor --json`: the process and its checks by name; each name given must be there."""
    r = hank(tmp_path, url, "doctor", "--json", *args, config=config or {"url": url, "model": "fake", "sandbox": False})
    checks = {}
    for line in r.stdout.splitlines():
        if line.strip():
            check = json.loads(line)
            checks[check["name"]] = check
    missing = [n for n in names if n not in checks]
    assert not missing, f"no check {missing} in:\n{r.stdout}{r.stderr}"
    return r, checks


def test_probe_a_model_that_calls_tools_and_reasons_apart(tmp_path, fake):
    script, seen, _, url = fake
    script.append(ping(reasoning_content="The user wants ping called with hello."))
    config = {"url": url, "model": "fake", "sandbox": False}
    r, c = doctor(tmp_path, url, "model", "tool_calls", "reasoning", config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert c["model"]["status"] == "ok" and c["model"]["value"] == url
    assert c["tool_calls"]["status"] == "ok" and c["tool_calls"]["value"] is True
    assert c["reasoning"]["status"] == "ok" and c["reasoning"]["value"] == "reasoning_content"
    for check in c.values():
        assert {"name", "status", "detail", "fix", "value"} <= set(check) and check["status"] in STATUSES, check
    assert len(seen) == 1  # one chat request
    assert seen[0]["model"] == "fake" and [t["function"]["name"] for t in seen[0]["tools"]] == ["ping"]
    assert (tmp_path / "config.yml").read_text() == yaml.safe_dump(config)  # suggests, never edits
    assert not (tmp_path / "runs").exists()  # not a run


def test_probe_the_model_named_with_its_extra_body(tmp_path, fake):
    script, seen, _, url = fake
    script.append(ping())
    config = {"sandbox": False, "default_model": "first", "models": {
        "first": {"url": DEAD, "model": "fake-first"},
        "second": {"url": url, "model": "fake-second", "extra_body": {"reasoning_effort": "low"}}}}  # fmt: skip
    r, c = doctor(tmp_path, url, "model", args=("--model", "second"), config=config)
    assert c["model"]["status"] == "ok" and c["model"]["value"] == url, r.stdout + r.stderr
    assert seen[0]["model"] == "fake-second" and seen[0]["reasoning_effort"] == "low"


def test_probe_of_an_unknown_model_name(tmp_path):
    r = hank(tmp_path, DEAD, "doctor", "--model", "nope")
    assert r.returncode != 0 and "unknown model 'nope'" in r.stderr, r.stdout + r.stderr


def test_probe_reasoning_in_the_reasoning_field(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping(reasoning="The user wants ping called with hello."))
    c = doctor(tmp_path, url, "reasoning")[1]["reasoning"]
    assert c["status"] == "ok" and c["value"] == "reasoning"


def test_probe_reasoning_left_in_the_content(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping(content="The user wants ping called with hello.\n</think>\n"))
    c = doctor(tmp_path, url, "reasoning")[1]["reasoning"]
    assert c["status"] == "warn" and c["value"] == "content" and c["fix"]


def test_probe_no_reasoning_is_unknown(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping())
    c = doctor(tmp_path, url, "reasoning")[1]["reasoning"]
    assert c["status"] == "unknown" and c["value"] is None


def test_probe_a_model_that_answers_without_tools_in_text(tmp_path, fake):
    script, _, _, url = fake
    script.append(reply(content="Hello! How can I help?", finish="stop"))
    r = hank(tmp_path, url, "doctor")
    assert r.returncode == 1, r.stdout + r.stderr
    lines = r.stdout.splitlines()
    found = [i for i, line in enumerate(lines) if line.split()[:2] == ["fail", "tool_calls:"]]
    assert found, r.stdout + r.stderr
    assert lines[found[0] + 1].split()[0] == "fix:", r.stdout


def test_probe_a_tool_call_written_as_text(tmp_path, fake):
    script, _, _, url = fake
    text = '<tool_call>\n{"name": "ping", "arguments": {"word": "hello"}}\n</tool_call>'
    script.append(reply(content=text, finish="stop"))
    r, c = doctor(tmp_path, url, "tool_calls")
    assert r.returncode == 1
    assert c["tool_calls"]["status"] == "fail" and c["tool_calls"]["value"] is False
    assert "as text" in c["tool_calls"]["detail"]


def test_probe_a_server_that_does_not_answer(tmp_path):
    r, c = doctor(tmp_path, DEAD, "model", "tool_calls", "reasoning")
    assert r.returncode == 1
    assert c["model"]["status"] == "fail" and DEAD in c["model"]["detail"] and "url" in c["model"]["fix"]
    for name in ("tool_calls", "reasoning"):
        assert c[name]["status"] == "unknown" and c[name]["value"] is None, c[name]


def test_probe_a_server_error_is_not_retried(tmp_path, fake):
    script, seen, _, url = fake
    script.append(500)
    r, c = doctor(tmp_path, url, "model")
    assert r.returncode == 1
    assert c["model"]["status"] == "fail" and "500" in c["model"]["detail"]
    assert len(seen) == 1


def test_probe_another_model_answers(tmp_path, fake):
    script, _, _, url = fake  # LM Studio answers a model id it does not know with the model it has loaded
    script.append({**ping(), "model": "loaded-model"})
    r, c = doctor(tmp_path, url, "model")
    assert r.returncode == 0 and c["model"]["status"] == "warn", r.stdout + r.stderr
    assert "loaded-model" in c["model"]["detail"] and "set model to loaded-model" in c["model"]["fix"]
    script.append({**ping(), "model": "fake-2026-01-01"})  # a dated name of the same model is the same model
    assert doctor(tmp_path, url, "model")[1]["model"]["status"] == "ok"


def test_context_reported_by_lm_studio_once_the_model_is_loaded(tmp_path, fake):
    script, _, before, url = fake  # LM Studio reports the size of a loaded model only: the probe's request loads it
    before[0] = lambda: PAGES.update({"/api/v0/models/fake": {"loaded_context_length": 65536}})
    script.append(ping())
    c = doctor(tmp_path, url, "context")[1]["context"]
    assert c["status"] == "ok" and c["value"] == 65536


def test_context_reported_by_llama_cpp_and_small(tmp_path, fake):
    script, _, _, url = fake
    PAGES["/props"] = {"default_generation_settings": {"n_ctx": 16384}}
    script.append(ping())
    c = doctor(tmp_path, url, "context")[1]["context"]
    assert c["status"] == "warn" and c["value"] == 16384 and "32768" in c["fix"]


def test_context_not_reported_is_unknown(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping())
    c = doctor(tmp_path, url, "context")[1]["context"]
    assert c["status"] == "unknown" and c["value"] is None
    assert "32768" in c["detail"] and "context_tokens" in c["fix"]


def test_context_configured(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping())
    config = {"url": url, "model": "fake", "sandbox": False, "context_tokens": 131072}
    c = doctor(tmp_path, url, "context", config=config)[1]["context"]
    assert c["status"] == "ok" and c["value"] == 131072 and "context_tokens" in c["detail"]


def machine(tmp_path, monkeypatch, *names, tools=None, config=None, extra_path=(), env=None):
    """`hank doctor --json` with only `tools` on PATH (name: shell script body) and an empty home; the model server
    is down, which does not matter here. Returns the checks by name."""
    bin_dir, home = tmp_path / "bin", tmp_path / "home"
    bin_dir.mkdir(exist_ok=True)
    home.mkdir(exist_ok=True)
    for name, body in (tools or {}).items():
        exe = bin_dir / name
        exe.write_text(f"#!/bin/sh\n{body}\n")
        exe.chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_dir), *extra_path]))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("HANDYHANK_PLAYWRIGHT_CORE", raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    return doctor(tmp_path, DEAD, *names, config=config)[1]


def test_machine_tools_on_the_path(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "ffmpeg", "openscad", "node", tools={"ffmpeg": "exit 0", "node": "exit 0"})
    assert c["ffmpeg"]["status"] == "ok" and c["ffmpeg"]["value"] == str(tmp_path / "bin" / "ffmpeg")
    assert c["node"]["status"] == "ok" and c["node"]["value"] == str(tmp_path / "bin" / "node")
    scad = c["openscad"]
    assert scad["status"] == "warn" and scad["value"] is None
    assert "sudo apt install openscad" in scad["fix"] and "brew install --cask openscad" in scad["fix"]


def test_machine_missing_tools_say_how_to_install_them(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "ffmpeg", "node", "playwright-core")
    assert c["ffmpeg"]["status"] == "warn" and c["ffmpeg"]["value"] is None
    assert "sudo apt install ffmpeg" in c["ffmpeg"]["fix"] and "brew install ffmpeg" in c["ffmpeg"]["fix"]
    assert c["node"]["status"] == "warn" and "nodejs.org" in c["node"]["fix"]
    pw = c["playwright-core"]
    assert pw["status"] == "warn" and pw["value"] is None
    assert "npx playwright install chromium" in pw["fix"] and "HANDYHANK_PLAYWRIGHT_CORE" in pw["fix"]


def test_machine_playwright_core_named_by_the_environment(tmp_path, monkeypatch):
    folder = tmp_path / "playwright-core"
    folder.mkdir()
    env = {"HANDYHANK_PLAYWRIGHT_CORE": str(folder)}
    c = machine(tmp_path, monkeypatch, "playwright-core", env=env)["playwright-core"]
    assert c["status"] == "ok" and c["value"] == str(folder)


def test_machine_pillow_for_images(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "pillow")["pillow"]
    if importlib.util.find_spec("PIL"):
        assert c["status"] == "ok" and c["value"] is True
    else:
        assert c["status"] == "warn" and c["value"] is False and "handyhank[images]" in c["fix"]


def test_machine_without_the_sandbox(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "sandbox", "path", extra_path=["/tmp/hank-doctor-test/bin"])
    assert c["sandbox"]["status"] == "warn" and "sandbox: false" in c["sandbox"]["detail"]
    assert c["sandbox"]["value"] is None
    assert c["path"]["status"] == "ok" and c["path"]["value"] == []  # nothing hides /tmp then


@LINUX
def test_machine_sandbox_without_bubblewrap(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "sandbox", config=SANDBOX_ON)["sandbox"]
    assert c["status"] == "fail" and c["value"] is None and "sudo apt install bubblewrap" in c["fix"]


@LINUX
def test_machine_sandbox_that_cannot_start(tmp_path, monkeypatch):
    bwrap = 'echo "bwrap: setting up uid map: Permission denied" >&2\nexit 1'
    c = machine(tmp_path, monkeypatch, "sandbox", tools={"bwrap": bwrap}, config=SANDBOX_ON)["sandbox"]
    assert c["status"] == "fail" and "setting up uid map: Permission denied" in c["detail"]
    assert "kernel.apparmor_restrict_unprivileged_userns=0" in c["fix"]


@LINUX
def test_machine_sandbox_that_starts(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "sandbox", tools={"bwrap": "exit 0"}, config=SANDBOX_ON)["sandbox"]
    assert c["status"] == "ok" and c["value"] == str(tmp_path / "bin" / "bwrap")


@LINUX
def test_machine_path_folders_under_tmp_are_hidden_by_the_sandbox(tmp_path, monkeypatch):
    extra = ["/tmp/hank-doctor-test/bin"]
    c = machine(tmp_path, monkeypatch, "path", tools={"bwrap": "exit 0"}, config=SANDBOX_ON, extra_path=extra)
    assert c["path"]["status"] == "warn" and extra[0] in c["path"]["value"] and extra[0] in c["path"]["detail"]


def test_machine_web_search_by_the_foreman_by_default(tmp_path, monkeypatch):
    c = machine(tmp_path, monkeypatch, "web_search")["web_search"]
    assert c["status"] == "ok" and c["value"] == "foreman"


def test_machine_searxng_that_answers(tmp_path, monkeypatch, fake):
    url = fake[3]
    PAGES["/search?q=hank&format=json"] = {"results": []}
    config = {"url": DEAD, "model": "fake", "sandbox": False,
              "web_search": {"backend": "searxng", "url": url.split("/v1/")[0]}}  # fmt: skip
    c = machine(tmp_path, monkeypatch, "web_search", config=config)["web_search"]
    assert c["status"] == "ok" and c["value"] == "searxng"


def test_machine_searxng_that_does_not_answer(tmp_path, monkeypatch):
    config = {"url": DEAD, "model": "fake", "sandbox": False,
              "web_search": {"backend": "searxng", "url": "http://127.0.0.1:1"}}  # fmt: skip
    c = machine(tmp_path, monkeypatch, "web_search", config=config)["web_search"]
    assert c["status"] == "fail" and "http://127.0.0.1:1" in c["detail"] and "json" in c["fix"]


def test_context_while_the_server_is_down(tmp_path):
    config = {"url": DEAD, "model": "fake", "sandbox": False, "context_tokens": 16384}
    c = doctor(tmp_path, DEAD, "context", config=config)[1]["context"]
    assert c["status"] == "warn" and c["value"] == 16384  # the configured size is still checked
    c = doctor(tmp_path, DEAD, "context")[1]["context"]
    assert c["status"] == "unknown" and c["value"] is None and c["detail"] == "no reply from the model"
