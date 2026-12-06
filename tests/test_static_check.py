"""Issue #15: a static check of the files the run changed, at finish; only errors the run added count."""

import shutil
import subprocess

import pytest

from handyhank import tools

AST = "python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' {file}"


def repo(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "start"], check=True)
    return tmp_path


def test_lint_command_spec_then_config_then_defaults(tmp_path, monkeypatch):
    monkeypatch.setitem(tools.CFG, "lint", {".sh": "shellcheck {file}"})
    assert tools.lint_command({"lint": {".py": "mylint {file}"}}, str(tmp_path), "a.py") == "mylint {file}"
    assert tools.lint_command({"lint": {".py": None}}, str(tmp_path), "pkg/a.py") is None
    assert tools.lint_command({}, str(tmp_path), "run.sh") == "shellcheck {file}"
    monkeypatch.setitem(tools.CFG, "lint", {})
    assert tools.lint_command({}, str(tmp_path), "run.sh") == "bash -n {file}"
    assert tools.lint_command({}, str(tmp_path), "notes.txt") is None
    assert tools.lint_command({"lint": False}, str(tmp_path), "run.sh") is None  # off for the whole spec


def test_default_for_python_is_ruff_pyflakes_or_a_parse(tmp_path, monkeypatch):
    monkeypatch.setitem(tools.CFG, "lint", {})
    cmd = tools.lint_command({}, str(tmp_path), "a.py")
    assert cmd is not None and cmd.endswith("{file}")
    assert ("--select F" in cmd) if "ruff" in cmd else ("ast" in cmd or "py_compile" in cmd)
    assert "py_compile" not in cmd  # it would leave __pycache__ in the work


def test_a_new_error_in_a_changed_file_is_found(tmp_path):
    wt = repo(tmp_path, {"pkg/a.py": "x = 1\n"})
    (wt / "pkg/a.py").write_text("def f(:\n")
    errs = tools.new_static_errors({"lint": {".py": AST}}, str(wt), ["pkg/a.py"])
    assert errs and any("pkg/a.py" in e for e in errs), errs


def test_an_error_the_file_had_before_the_run_does_not_count(tmp_path):
    wt = repo(tmp_path, {"old.py": "def f(:\n"})
    (wt / "old.py").write_text("# a comment above\n\n\ndef f(:\n")  # the same error, on another line
    assert tools.new_static_errors({"lint": {".py": AST}}, str(wt), ["old.py"]) == []


def test_an_old_error_does_not_count_with_the_projects_ruff(tmp_path, monkeypatch):
    monkeypatch.setitem(tools.CFG, "lint", {})
    wt = repo(tmp_path, {"a.py": "import os\n"})  # F401, before the run
    ruff = wt / ".venv/bin/ruff"
    ruff.parent.mkdir(parents=True)
    ruff.write_text("#!/bin/sh\necho \"a.py:1: F401 'os' imported but unused\"\nexit 1\n")
    ruff.chmod(0o755)
    (wt / "a.py").write_text("import os\n# changed\n")  # the same error, still there
    assert tools.new_static_errors({}, str(wt), ["a.py"]) == []


def test_an_old_error_does_not_count_when_the_work_is_a_subfolder(tmp_path):
    repo(tmp_path, {"app/old.py": "def f(:\n"})
    wt = tmp_path / "app"
    (wt / "old.py").write_text("# a comment above\n\ndef f(:\n")
    assert tools.new_static_errors({"lint": {".py": AST}}, str(wt), ["old.py"]) == []


def test_a_new_file_counts_and_a_removed_one_is_skipped(tmp_path):
    wt = repo(tmp_path, {"gone.sh": "echo hi\n"})
    (wt / "gone.sh").unlink()
    (wt / "new.sh").write_text("if then fi\n")
    errs = tools.new_static_errors({}, str(wt), ["gone.sh", "new.sh"])
    assert errs and all("new.sh" in e for e in errs), errs


def test_files_without_a_linter_and_clean_files_give_nothing(tmp_path):
    wt = repo(tmp_path, {"a.py": "x = 1\n"})
    (wt / "a.py").write_text("x = 2\n")
    (wt / "notes.txt").write_text("((( not code\n")
    assert tools.new_static_errors({"lint": {".py": AST}}, str(wt), ["a.py", "notes.txt"]) == []


def test_work_outside_git_counts_every_error(tmp_path):
    (tmp_path / "b.sh").write_text("if then fi\n")
    assert tools.new_static_errors({}, str(tmp_path), ["b.sh"])


@pytest.mark.skipif(not shutil.which("ruff"), reason="ruff is not on PATH")
def test_ruff_finds_the_missing_import_of_task_21(tmp_path, monkeypatch):
    monkeypatch.setitem(tools.CFG, "lint", {})
    wt = repo(tmp_path, {"m.py": "def f():\n    return 1\n"})
    (wt / "m.py").write_text("def f():\n    with contextlib.suppress(OSError):\n        return 1\n")
    errs = tools.new_static_errors({}, str(wt), ["m.py"])
    assert any("contextlib" in e for e in errs), errs
    assert not list(wt.rglob("__pycache__")) and not (wt / ".ruff_cache").exists()
