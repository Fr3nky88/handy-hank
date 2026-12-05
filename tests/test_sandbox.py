"""The sandbox, for real where the machine has one (bubblewrap on Linux, sandbox-exec on macOS): writes only in the
project, the run's tmp, package caches and `writable_dirs`; the home hidden but for its toolchains and `readable_dirs`;
credentials hidden; git read-only for the model; no keys in the environment."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import sandbox_works

from handyhank import sandbox, tools

REAL = sandbox_works()
real = pytest.mark.skipif(not REAL, reason="no sandbox on this machine (bubblewrap on Linux, sandbox-exec on macOS)")


@pytest.fixture
def box():
    """A fake home with credentials and a cache, a git project, the run's tmp, an extra writable dir and one outside.
    Not under the temp dir: the Linux sandbox puts the run's tmp in place of /tmp."""
    base = Path(tempfile.mkdtemp(prefix="hank-sandbox-test-", dir=os.path.expanduser("~")))
    for d in ("project", "runtmp", "extra", "outside", "home/.ssh", "home/.cache/pip", "home/.cache/mailer"):
        (base / d).mkdir(parents=True)
    (base / "home/.cache/mailer/inbox").write_text("PRIVATE-MAIL\n")
    (base / "home/.ssh/id_test").write_text("SECRET-KEY\n")
    (base / "home/.git-credentials").write_text("SECRET-TOKEN\n")
    (base / "home/notes.txt").write_text("PRIVATE-NOTE\n")
    subprocess.run(["git", "init", "-q", str(base / "project")], check=True)
    yield base
    shutil.rmtree(base, ignore_errors=True)


def sh(box, command, readable=(), path=None):
    """Run a command in the sandbox from a fresh Python with the fake home as HOME (sandbox.py reads it at import)."""
    script = (
        "import json, subprocess, sys\nfrom handyhank import sandbox\na = json.loads(sys.argv[1])\n"
        "r = subprocess.run(sandbox.build_argv(*a), cwd=a[1], capture_output=True, text=True)\n"
        "print(r.stdout + r.stderr, end='')\nsys.exit(r.returncode)"
    )
    args = [command, str(box / "project"), str(box / "runtmp"), [str(box / "extra")], {}, False, None, list(readable)]
    env = {k: v for k, v in os.environ.items() if k != "HANDYHANK_CONFIG"} | {"HOME": str(box / "home")}
    if path:
        env["PATH"] = path + os.pathsep + env["PATH"]
    return subprocess.run([sys.executable, "-c", script, json.dumps(args)], env=env, capture_output=True, text=True)


@real
def test_writes_in_the_project_the_runs_tmp_the_caches_and_writable_dirs(box):
    writes = f'echo p > made.txt; echo t > "$TMPDIR/t.txt"; echo e > {box}/extra/e.txt; echo c > "$HOME/.cache/pip/c"'
    r = sh(box, writes)
    assert r.returncode == 0, r.stdout
    for f in ("project/made.txt", "runtmp/t.txt", "extra/e.txt", "home/.cache/pip/c"):
        assert (box / f).exists(), f


@real
def test_other_caches_are_hidden_and_new_ones_stay_in_the_run(box):
    r = sh(box, 'cat "$HOME/.cache/mailer/inbox"; mkdir -p "$HOME/.cache/newtool" && echo n > "$HOME/.cache/newtool/n"')
    assert "PRIVATE-MAIL" not in r.stdout, r.stdout
    assert not (box / "home/.cache/newtool").exists()
    if sys.platform == "linux":  # an empty ~/.cache for the run: a tool that writes a cache still works
        assert r.returncode == 0, r.stdout


@real
def test_writes_anywhere_else_fail(box):
    for target in (box / "outside/x.txt", box / "home/x.txt"):
        r = sh(box, f"echo x > {target}")
        assert r.returncode != 0 and not target.exists(), r.stdout


@real
def test_credentials_are_hidden(box):
    r = sh(box, 'cat "$HOME/.ssh/id_test" "$HOME/.git-credentials"', readable=[str(box / "home")])
    assert "SECRET" not in r.stdout, r.stdout  # even with the whole home shown by the spec


@real
def test_the_home_is_hidden_but_its_toolchains_and_readable_dirs(box):
    tool = box / "home/apps/mytool/bin/mytool"  # a toolchain in the home, linked from a folder on PATH
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\necho tool-ran\n")
    tool.chmod(0o755)
    (box / "home/.local/bin").mkdir(parents=True)
    (box / "home/.local/bin/mytool").symlink_to(tool)
    (box / "home/.local/bin/plain").write_text("#!/bin/sh\n")  # a file on PATH does not show its parent folder
    (box / "home/.local/share").mkdir()
    (box / "home/.local/share/mail.txt").write_text("PRIVATE-NOTE\n")
    lib = box / "home/conda/lib/data.txt"  # a toolchain whose bin/ is on PATH reads its own lib/
    lib.parent.mkdir(parents=True)
    lib.write_text("lib-read\n")
    (box / "home/conda/bin").mkdir()
    (box / "home/conda/bin/condatool").write_text('#!/bin/sh\ncat "$(dirname "$0")/../lib/data.txt"\n')
    (box / "home/conda/bin/condatool").chmod(0o755)
    (box / "home/conda/secret.txt").write_text("PRIVATE-NOTE\n")  # beside bin/ and lib/: still hidden
    (box / "home/bin").mkdir()  # ~/bin on PATH shows itself, not the whole home
    (box / "home/data").mkdir()
    (box / "home/data/table.csv").write_text("a,b\n")
    command = 'mytool; condatool; cat "$HOME/data/table.csv"; '
    command += 'cat "$HOME/notes.txt" "$HOME/.local/share/mail.txt" "$HOME/conda/secret.txt" 2>/dev/null; '
    command += 'echo home:; ls -1 "$HOME"'
    path = os.pathsep.join(str(box / p) for p in ("home/.local/bin", "home/conda/bin", "home/bin"))
    r = sh(box, command, readable=[str(box / "home/data")], path=path)
    assert "tool-ran" in r.stdout and "lib-read" in r.stdout and "a,b" in r.stdout, r.stdout
    assert "PRIVATE-NOTE" not in r.stdout and ".bash_profile" not in r.stdout + r.stderr, r.stdout + r.stderr
    if sys.platform != "darwin":  # macOS shows the names in the folders above the project (its getcwd needs them)
        assert "notes.txt" not in r.stdout.split("home:")[1].split(), r.stdout


@real
def test_git_is_read_only(box):
    assert sh(box, "git status --short").returncode == 0
    r = sh(box, "touch .git/x")
    assert r.returncode != 0 and not (box / "project/.git/x").exists()


def test_the_macos_profile(monkeypatch, tmp_path):
    """On macOS the command runs under sandbox-exec with a profile naming the writable roots and the hidden paths."""
    monkeypatch.setattr(sandbox.sys, "platform", "darwin")
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    wt, tmp, extra = (str(tmp_path / d) for d in ("project", "runtmp", "extra"))
    argv = sandbox.build_argv("echo hi", wt, tmp, [extra], {"A": "1"})
    i = argv.index("/usr/bin/sandbox-exec")
    assert argv[0] == "env" and f"TMPDIR={tmp}" in argv[:i] and "A=1" in argv[:i]
    assert argv[i + 1] == "-p" and argv[i + 3 :] == ["bash", "-c", "echo hi"]
    profile = argv[i + 2]
    assert "(deny file-write*" in profile and f"(deny file-read* (subpath {json.dumps(sandbox.HOME)}))" in profile
    for p in (wt, tmp, extra, os.path.join(sandbox.HOME, ".ssh"), os.path.join(sandbox.HOME, ".git-credentials")):
        assert json.dumps(os.path.realpath(p)) in profile, p
    assert "docker.sock" in profile
    allowed = sandbox.build_argv("true", wt, tmp, allow_docker=True)
    assert "docker.sock" not in allowed[allowed.index("/usr/bin/sandbox-exec") + 2]


def test_no_sandbox_on_other_systems(monkeypatch):
    monkeypatch.setattr(sandbox.sys, "platform", "win32")
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    with pytest.raises(OSError, match="sandbox: false"):
        sandbox.build_argv("echo hi", "C:/project", "C:/tmp")


def test_in_the_sandbox_the_commands_get_no_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "SECRET-ENV")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/run/user/1000/agent")
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    env = tools.task_env({"MINE": "set by the spec"}, sandbox=True)
    assert "OPENAI_API_KEY" not in env and "SSH_AUTH_SOCK" not in env
    assert env["MINE"] == "set by the spec" and env["LC_ALL"] == "C.UTF-8" and env["PATH"] == os.environ["PATH"]
    assert tools.task_env(sandbox=False)["OPENAI_API_KEY"] == "SECRET-ENV"  # no sandbox: the user's own permissions


@real
def test_a_command_in_the_sandbox_does_not_see_a_key(box, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "SECRET-ENV")
    monkeypatch.setitem(sandbox.CFG, "sandbox", True)
    toolbox = tools.Toolbox({"env": {"MINE": "ok"}}, str(box / "project"), SimpleNamespace(tmp=str(box / "runtmp")))
    out = toolbox.bash("echo key=$OPENAI_API_KEY mine=$MINE")
    assert "SECRET" not in out and "mine=ok" in out, out
