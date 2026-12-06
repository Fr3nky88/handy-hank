"""Guards that look at the effect, not at the shape of a command (issue #12): the reading block counts every step
that changed no file of the work, whatever its command; a command that puts files the run changed back to an older
version is named in its result, with a copy to restore from; the project's own formatter runs after each edit."""

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import call, hank, reply, run_id

BLOCKED = (
    "HARNESS: BLOCKED: {n} steps without a change to the work's files: the result of this call is withheld. "
    "Make the change the task needs with edit_file or write_file; if the work is done, call finish (it runs the "
    "checks); or ask the foreman with ask_foreman."
)
WARNING = (
    "WARNING: {n} steps without a change to the work's files; reading is blocked at {max}. "
    "Make the change the task needs, or call finish if the work is done."
)
PUT_BACK = (
    "HARNESS: this command put back to an older version (committed, or as at the run's start) files you had "
    "changed: {files}. Hank saved them from before the command; to get your changes back, run: {cps}. Never put "
    "your files back to an older version: to isolate a failure, copy the project aside and try there."
)
CHANGED = "HARNESS: the formatter ({cmd}) changed {path}: re-read it before the next edit_file."
SAME = "HARNESS: the formatter ({cmd}) left {path} as it was."
FAILED = (
    "HARNESS: the formatter ({cmd}) failed (rc={rc}): {output}\nYour edit of {path} is kept as you wrote it; go on "
    "with the task, without looking for the formatter."
)
BAD_FORMAT = "format maps a file suffix such as .py to a command with {file} in it, such as ruff format {file}"
FINISH = reply([call("finish", summary="done")])


def update(spec, **extra):
    path = Path(spec)
    path.write_text(
        yaml.safe_dump({**yaml.safe_load(path.read_text()), "checks": [{"name": "ok", "cmd": "true"}], **extra})
    )


def step(name, **args):
    return reply([call(name, **args)])


def bash(command):
    return step("bash", command=command)


def results(seen):
    """The result of each step: step k's result is the last message of request k."""
    return {k: s["messages"][-1]["content"] for k, s in enumerate(seen) if k}


def commit(repo):
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *who, "commit", "-qm", "start"], cwd=repo, check=True)


def tool(path, log, then=""):
    """An executable fake formatter: it appends its arguments to `log` as one line "[args]", then runs `then`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/sh\necho "[$*]" >> "{log}"\n{then}\n')
    path.chmod(0o755)
    return path


def logged(log):
    return log.read_text().splitlines() if log.exists() else []


# --- 1. the reading block by effect


def test_block_by_the_effect_not_by_the_command(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, max_explore=2, max_steps=20)
    script += [
        step("write_file", path="notes.txt", content="zebra42\n"),  # 1: progress
        step("read_file", path="notes.txt"),  # 2: 1 step without a change
        step("edit_file", path="notes.txt", old="nothere", new="x"),  # 3: a failed edit changed nothing: 2
        bash("touch notes.txt && cat notes.txt"),  # 4: only the mtime moved: blocked
        step("update_plan", plan="[ ] change notes.txt"),  # 5: neutral
        bash(f"touch {tmp_path}/scratch && sed -n 1p notes.txt"),  # 6: a file outside the work: blocked
        step("read_file", path="notes.txt"),  # 7: blocked
        bash("echo more >> notes.txt"),  # 8: the content changed: progress
        step("read_file", path="notes.txt"),  # 9: shown
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert out[3].startswith("ERROR"), "an edit is never blocked"
    assert out[4].startswith(BLOCKED.format(n=2)), out[4]
    assert "zebra42" not in out[4], "a blocked command's output was shown"
    assert out[5].startswith("plan updated"), out[5]
    assert out[6].startswith(BLOCKED.format(n=3)), "a change outside the work (touch /tmp/...) lifted the block"
    assert (tmp_path / "scratch").exists(), "a blocked command still runs: only its result is withheld"
    assert out[7].startswith(BLOCKED.format(n=4)), out[7]
    assert out[8].startswith("rc=0"), "a command that changed a file of the work was blocked"
    assert "zebra42" in out[9] and "BLOCKED" not in out[9], "a change to the work did not lift the block"


def test_block_warning_before_it(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, max_explore=11, max_steps=20)
    reads = [step("read_file", path="notes.txt", offset=i) for i in range(1, 11)]  # 10 different reads
    script += [step("write_file", path="notes.txt", content="zebra42\n"), *reads, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert "WARNING" not in out[10], out[10]
    assert WARNING.format(n=10, max=11) in out[11], out[11]


# --- 2. work put back to an older version


@pytest.mark.parametrize("case", ["git", "git-dirty", "no-git"])
def test_put_back_work_is_named_and_saved(tmp_path, fake, spec, case):
    script, seen, _, url = fake
    repo = tmp_path / "repo"
    (repo / "app.py").write_text("v = 1\n")
    (repo / "other.py").write_text("w = 1\n")
    if case == "no-git":
        shutil.rmtree(repo / ".git")
        back = "printf 'v = 1\\n' > app.py && printf 'w = 1\\n' > other.py"  # as at the run's start
    else:
        commit(repo)
        back = "git show HEAD:app.py > app.py && git show HEAD:other.py > other.py"  # the committed version
    if case == "git-dirty":
        (repo / "app.py").write_text("v = 2\n")  # uncommitted at the start: the committed version is older
    update(spec, max_steps=20)
    script += [
        step("write_file", path="app.py", content="v = 3\n"),
        bash("printf 'v = 4\\n' > app.py"),  # changed again, not back to an older version
        bash(back),  # step 3
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert "older version" not in out[2], out[2]
    saved = tmp_path / "runs" / run_id(tmp_path) / "tmp" / "hank-saved"
    copy = saved / "3" / "app.py"
    cps = f"cp {shlex.quote(str(copy))} app.py"
    assert "\n" + PUT_BACK.format(files="app.py", cps=cps) in out[3], out[3]
    assert copy.read_text() == "v = 4\n", "the copy is not the content from before the command"
    assert os.listdir(saved) == ["3"] and os.listdir(saved / "3") == ["app.py"], "copies kept when nothing went back"
    assert (repo / "app.py").read_text() == "v = 1\n", "Hank restores nothing by itself"


def test_lesson_never_put_your_files_back():
    from handyhank import prompts

    text = (prompts.PKG_LESSONS / "software.md").read_text()
    (line,) = [x for x in text.splitlines() if x.startswith("- Leave git alone")]
    for words in ["stash, checkout, reset, restore or clean", "Never put your files back to an older version"]:
        assert words in line, line
    assert "git show HEAD:<file> > <file>" in line and "copy the project aside" in line, line


# --- 3. the project's formatter after each edit


def test_format_with_the_specs_mapping_after_each_edit(tmp_path, fake, spec):
    script, seen, _, url = fake
    log = tmp_path / "fmt.log"
    fmt = tool(tmp_path / "fmt.sh", log, "printf 'FORMATTED\\n' > \"$1\"")
    update(spec, format={".txt": f"sh {fmt} {{file}}"})
    script += [
        step("write_file", path="my notes.txt", content="hi\n"),
        step("edit_file", path="my notes.txt", old="FORMATTED", new="done"),  # the formatter's text, not hi
        step("write_file", path="readme.md", content="# hi\n"),  # no formatter for .md
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    cmd = f"sh {fmt} 'my notes.txt'"  # {file}: the path in the project, quoted for the shell
    assert out[1].startswith("OK: wrote my notes.txt"), out[1]
    assert CHANGED.format(cmd=cmd, path="my notes.txt") in out[1], out[1]
    assert out[2].startswith("OK: edited my notes.txt"), out[2]
    assert CHANGED.format(cmd=cmd, path="my notes.txt") in out[2], out[2]
    assert "formatter" not in out[3], out[3]
    assert logged(log) == ["[my notes.txt]", "[my notes.txt]"], "one run per edit, the path as one argument"
    assert (tmp_path / "repo" / "my notes.txt").read_text() == "FORMATTED\n"


def test_format_that_changes_nothing_or_fails_is_noted(tmp_path, fake, spec):
    script, seen, _, url = fake
    log = tmp_path / "fmt.log"
    keep = tool(tmp_path / "keep.sh", log)
    fail = tool(tmp_path / "fail.sh", log, "echo boom >&2; exit 3")
    update(spec, format={".txt": f"sh {keep} {{file}}", ".cfg": f"sh {fail} {{file}}"})
    script += [
        step("write_file", path="a.txt", content="hi\n"),
        step("write_file", path="b.cfg", content="x\n"),
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert SAME.format(cmd=f"sh {keep} a.txt", path="a.txt") in out[1], out[1]
    assert out[2].startswith("OK: wrote b.cfg"), out[2]
    assert FAILED.format(cmd=f"sh {fail} b.cfg", rc=3, output="boom", path="b.cfg") in out[2], out[2]
    assert (tmp_path / "repo" / "b.cfg").read_text() == "x\n"


DEFAULTS = [  # the project's files, the formatter's binary in the project, the file edited, the command expected
    ("ruff-pyproject", {"pyproject.toml": "[tool.ruff]\nline-length = 120\n"}, ".venv/bin/ruff", "hello.py",
     ".venv/bin/ruff format hello.py"),
    ("ruff-toml", {"ruff.toml": "line-length = 120\n"}, ".venv/bin/ruff", "hello.py", ".venv/bin/ruff format hello.py"),
    ("black", {"pyproject.toml": "[tool.black]\n"}, ".venv/bin/black", "hello.py", ".venv/bin/black -q hello.py"),
    ("prettierrc", {".prettierrc": "{}\n"}, "node_modules/.bin/prettier", "app.js",
     "node_modules/.bin/prettier --write app.js"),
    ("prettier-package", {"package.json": '{"devDependencies": {"prettier": "3.3.3"}}\n'}, "node_modules/.bin/prettier",
     "app.js", "node_modules/.bin/prettier --write app.js"),
    ("ruff-not-configured", {"pyproject.toml": "[project]\nname = 'x'\n"}, ".venv/bin/ruff", "hello.py", None),
    ("prettier-not-configured", {"package.json": '{"name": "x"}\n'}, "node_modules/.bin/prettier", "app.js", None),
]  # fmt: skip


@pytest.mark.parametrize(("files", "binary", "path", "cmd"), [d[1:] for d in DEFAULTS], ids=[d[0] for d in DEFAULTS])
def test_format_by_default_only_with_a_tool_the_project_configures(tmp_path, fake, spec, files, binary, path, cmd):
    script, seen, _, url = fake
    repo, log = tmp_path / "repo", tmp_path / "fmt.log"
    for name, text in files.items():
        (repo / name).write_text(text)
    tool(repo / binary, log, "printf 'x = 1\\n' > \"$2\"")
    update(spec, lint=False)  # this test is about formatters; the static check has its own tests
    script += [step("write_file", path=path, content="x=1\n"), FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    if cmd is None:  # never a formatter the project does not use: it would rewrite the whole file
        assert not logged(log) and "formatter" not in out[1], out[1]
        assert (repo / path).read_text() == "x=1\n"
    else:
        assert logged(log) == [f"[{cmd.split(' ', 1)[1]}]"], logged(log)
        assert CHANGED.format(cmd=cmd, path=path) in out[1], out[1]
        assert (repo / path).read_text() == "x = 1\n"


def test_format_mapping_of_the_config_and_the_spec(tmp_path, fake, spec):
    script, seen, _, url = fake
    repo, log_a, log_b, log_ruff = tmp_path / "repo", tmp_path / "a.log", tmp_path / "b.log", tmp_path / "ruff.log"
    a, b = tool(tmp_path / "a.sh", log_a), tool(tmp_path / "b.sh", log_b)
    (repo / "pyproject.toml").write_text("[tool.ruff]\n")
    tool(repo / ".venv/bin/ruff", log_ruff)
    config = {
        "url": url,
        "model": "fake",
        "sandbox": False,
        "format": {".txt": f"sh {a} {{file}}", ".md": f"sh {a} {{file}}"},
    }
    # the spec wins; empty: no formatter for .py; no static check here
    update(spec, format={".txt": f"sh {b} {{file}}", ".py": ""}, lint=False)
    script += [*(step("write_file", path=p, content="x\n") for p in ["x.txt", "y.md", "z.py"]), FINISH]
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert SAME.format(cmd=f"sh {b} x.txt", path="x.txt") in out[1], out[1]
    assert SAME.format(cmd=f"sh {a} y.md", path="y.md") in out[2], out[2]
    assert "formatter" not in out[3] and not logged(log_ruff), out[3]
    assert logged(log_a) == ["[y.md]"] and logged(log_b) == ["[x.txt]"]


@pytest.mark.parametrize("value", ["ruff format {file}", {"py": "ruff format {file}"}, {".py": "ruff format"}])
def test_format_a_wrong_mapping_in_the_spec(tmp_path, fake, spec, value):
    script, seen, _, url = fake
    update(spec, format=value)
    script.append(FINISH)  # a run that started would finish at once
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode != 0 and f"hank: {spec}: {BAD_FORMAT}" in r.stderr, r.stdout + r.stderr
    assert not seen, "the model was asked before the spec was checked"


def test_format_go_and_rust_by_default(tmp_path, monkeypatch):
    from handyhank import tools

    for name in ("gofmt", "rustfmt"):
        tool(tmp_path / "bin" / name, tmp_path / "fmt.log")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setitem(tools.CFG, "sandbox", False)
    repo = tmp_path / "repo"
    repo.mkdir()
    assert tools.format_command({}, str(repo), "main.go") is None, "no go.mod: not a Go project"
    (repo / "go.mod").write_text("module x\n")
    (repo / "Cargo.toml").write_text("[package]\n")
    assert tools.format_command({}, str(repo), "main.go") == "gofmt -w {file}"
    assert tools.format_command({}, str(repo), "src/lib.rs") == "rustfmt --edition 2021 {file}"


def test_format_never_a_binary_the_sandbox_hides(tmp_path, monkeypatch):
    """A .venv/bin/ruff that links into the hidden home is found on the host but fails in the sandbox at every edit."""
    from handyhank import sandbox, tools

    home = tmp_path / "home"
    hidden = tool(home / "elsewhere" / "ruff", tmp_path / "fmt.log")
    repo = home / "repo"
    (repo / ".venv" / "bin").mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[tool.ruff]\n")
    (repo / ".venv" / "bin" / "ruff").symlink_to(hidden)
    monkeypatch.setattr(sandbox, "HOME", str(home))
    monkeypatch.setitem(tools.CFG, "sandbox", True)
    monkeypatch.setenv("PATH", "/nonexistent")
    assert tools.format_command({}, str(repo), "a.py") is None
    (repo / ".venv" / "bin" / "ruff").unlink()
    shutil.copy(hidden, repo / ".venv" / "bin" / "ruff")  # a real file in the project: the sandbox shows it
    assert tools.format_command({}, str(repo), "a.py") == ".venv/bin/ruff format {file}"
    assert tools.format_command({"readable_dirs": [str(home / "elsewhere")]}, str(repo), "a.py")
