"""Private tasks and the network (issue #3). `network: false` takes the network away from the task's commands and
from Hank's own web tools; `secrets: [NAMES]` hands named variables of Hank's environment to the commands and masks
their values in everything the foreman reads; `private: true` is both, with every model of the run on this machine
or its local network."""

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from conftest import call, hank, reply, run_id, sandbox_works

from handyhank import sandbox, tools

SECRET = "tok-4f9a2c7e1b"
MASK = "[secret HANK_TEST_TOKEN]"
WEB = {"web_fetch", "web_search"}
REAL = sandbox_works()
real = pytest.mark.skipif(not REAL, reason="no sandbox on this machine (bubblewrap on Linux, sandbox-exec on macOS)")


def update(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


def tool_names(request):
    return {t["function"]["name"] for t in request["tools"]}


@pytest.fixture
def home_dirs():
    """A project and a run tmp under the home: the Linux sandbox puts the run's tmp in place of /tmp."""
    base = Path(tempfile.mkdtemp(prefix="hank-private-test-", dir=os.path.expanduser("~")))
    (base / "project").mkdir()
    (base / "runtmp").mkdir()
    yield base
    shutil.rmtree(base, ignore_errors=True)


# --- network: false


def test_no_network_in_the_sandbox_argv(monkeypatch, tmp_path):
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    wt, tmp = str(tmp_path / "project"), str(tmp_path / "runtmp")
    monkeypatch.setattr(sandbox.sys, "platform", "linux")
    assert "--unshare-net" in sandbox.build_argv("true", wt, tmp, network=False)
    assert "--unshare-net" not in sandbox.build_argv("true", wt, tmp)
    monkeypatch.setattr(sandbox.sys, "platform", "darwin")

    def profile(argv):
        return argv[argv.index("/usr/bin/sandbox-exec") + 2]

    assert '(deny network-outbound (remote ip "*:*"))' in profile(sandbox.build_argv("true", wt, tmp, network=False))
    assert "(deny network-outbound (remote ip" not in profile(sandbox.build_argv("true", wt, tmp))


@real
def test_without_network_a_command_cannot_connect_but_has_its_loopback(home_dirs, monkeypatch):
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    out = "import socket\nprint('started', flush=True)\n"
    out += "s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen()\n"
    out += "socket.create_connection(s.getsockname(), 3); print('loopback ok', flush=True)\n"
    out += "socket.create_connection(('1.1.1.1', 53), 3); print('internet ok', flush=True)\n"
    argv = sandbox.build_argv(f"python3 -c {shlex.quote(out)}", str(home_dirs / "project"), str(home_dirs / "runtmp"),
                              network=False)  # fmt: skip
    r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    assert "started" in r.stdout and "loopback ok" in r.stdout, r.stdout + r.stderr
    assert "internet ok" not in r.stdout and r.returncode != 0, r.stdout


def test_without_network_no_web_tools_and_the_model_is_told(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, topics=["research"], network=False)
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not WEB & tool_names(seen[0]), tool_names(seen[0])
    assert "no network" in json.dumps(seen[0]["messages"]).lower()


def test_with_the_network_the_web_tools_stay(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, topics=["research"])
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    assert tool_names(seen[0]) >= WEB


# --- secrets


@real
def test_a_secret_reaches_the_commands_and_nothing_else_does(home_dirs, monkeypatch):
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    monkeypatch.setenv("HANK_TEST_TOKEN", SECRET)
    monkeypatch.setenv("OTHER_API_KEY", "not-for-the-task")
    box = tools.Toolbox({"secrets": ["HANK_TEST_TOKEN"]}, str(home_dirs / "project"),
                        SimpleNamespace(tmp=str(home_dirs / "runtmp")))  # fmt: skip
    out = box.bash('echo "token=$HANK_TEST_TOKEN other=$OTHER_API_KEY"')
    assert f"token={SECRET}" in out and "not-for-the-task" not in out, out


def test_a_secret_is_masked_in_everything_the_foreman_reads(tmp_path, fake, spec, monkeypatch):
    script, seen, _, url = fake
    monkeypatch.setenv("HANK_TEST_TOKEN", SECRET)
    update(spec, secrets=["HANK_TEST_TOKEN"])
    script += [reply([call("bash", command="echo $HANK_TEST_TOKEN")])]
    script += [reply([call("ask_foreman", question=f"Is {SECRET} the right token?")])]
    first = hank(tmp_path, url, "run", spec)
    assert first.returncode == 3, first.stdout + first.stderr
    assert SECRET in json.dumps(seen[1]["messages"])  # the model itself saw the value: it runs on this machine
    rid = run_id(tmp_path)
    monkeypatch.delenv("HANK_TEST_TOKEN")  # the foreman's later commands need not have the variable to mask it
    status = hank(tmp_path, url, "status", rid)
    assert MASK in status.stdout, status.stdout
    script += [reply([call("write_file", path="hello.txt", content="hi\n")])]
    script += [reply([call("finish", summary=f"Used {SECRET} and wrote hello.txt")])]
    resumed = hank(tmp_path, url, "resume", rid, "Yes.")
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    report = hank(tmp_path, url, "report", rid)
    assert MASK in report.stdout, report.stdout
    watch = hank(tmp_path, url, "watch", rid, "--steps")
    outputs = [first, status, resumed, report, watch]
    for r in outputs:
        assert SECRET not in r.stdout + r.stderr, r.stdout + r.stderr
    folder = tmp_path / "runs" / rid
    for name in ("report.md", "events.jsonl", "log.txt"):  # files the foreman may open
        if (folder / name).exists():
            assert SECRET not in (folder / name).read_text(), name


def test_a_secret_that_is_not_set_is_refused_before_any_setup(tmp_path, fake, spec, monkeypatch):
    monkeypatch.delenv("HANK_MISSING_TOKEN", raising=False)
    update(spec, secrets=["HANK_MISSING_TOKEN"])
    r = hank(tmp_path, fake[3], "run", spec)
    assert r.returncode not in (0, 3) and "HANK_MISSING_TOKEN" in r.stderr, r.stdout + r.stderr
    assert not (tmp_path / "runs").exists() or not [d for d in os.listdir(tmp_path / "runs") if d[0] != "."]


# --- private: true


def test_a_private_task_has_no_network(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, topics=["research"], private=True)
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not WEB & tool_names(seen[0])


def test_a_private_task_refuses_a_model_off_the_local_network(tmp_path, fake, spec):
    update(spec, private=True)
    remote = "http://8.8.8.8:1234/v1/chat/completions"
    r = hank(tmp_path, fake[3], "run", spec, config={"url": remote, "model": "fake", "sandbox": False})
    assert r.returncode not in (0, 3) and "8.8.8.8" in r.stderr and "private" in r.stderr, r.stdout + r.stderr
    assert not (tmp_path / "runs").exists() or not [d for d in os.listdir(tmp_path / "runs") if d[0] != "."]


def test_a_private_task_refuses_a_judge_off_the_local_network(tmp_path, fake, spec):
    url = fake[3]
    update(spec, private=True, judge_model="remote")
    models = {"local": {"url": url, "model": "fake"}, "remote": {"url": "http://8.8.8.8:1/v1", "model": "big"}}
    config = {"sandbox": False, "default_model": "local", "models": models}
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode not in (0, 3) and "remote" in r.stderr and "private" in r.stderr, r.stdout + r.stderr


def test_a_private_task_accepts_this_machine_and_the_local_network(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, private=True)
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    assert hank(tmp_path, url, "run", spec).returncode == 0  # 127.0.0.1
    from handyhank.models import is_local  # the rule itself, for addresses no test server has

    for ok in ("http://localhost:1234/v1", "http://192.168.1.20:8080/v1", "http://10.0.0.5/v1", "http://[::1]:1234/v1"):
        assert is_local(ok), ok
    for no in ("http://8.8.8.8/v1", "https://api.openai.com/v1", "http://not-a-host.invalid/v1"):
        assert not is_local(no), no
