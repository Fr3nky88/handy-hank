"""Any task, not only code: a generic system prompt, lessons by topic, declared outputs checked at finish."""

import argparse
import base64
import io
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml
from conftest import call, hank, reply

from handyhank import cli, config, prompts
from handyhank.tools import task_env


def update(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


@pytest.fixture
def prompt(tmp_path, monkeypatch, spec):
    """The system prompt and first message `hank run` builds for the spec; the run is not started."""
    monkeypatch.setattr(prompts, "USER_LESSONS_DIR", tmp_path / "lessons")
    monkeypatch.setattr("handyhank.run.RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setitem(config.CFG, "models", {"m": {"url": "http://127.0.0.1:9/v1/chat/completions", "model": "x"}})
    monkeypatch.setitem(config.CFG, "default_model", "m")
    started = []
    monkeypatch.setattr(cli, "guarded", lambda run, st: started.append(st))

    def build(**extra):
        update(spec, **extra)
        cli.cmd_run(argparse.Namespace(spec=spec, background=False))
        return [m["content"] for m in started[-1]["messages"][:2]]

    return build


def test_the_system_prompt_is_generic_and_only_a_code_project_gets_the_software_lesson(prompt, tmp_path):
    system, _ = prompt()  # a folder with no code in it
    assert "software engineer" not in system.lower()
    assert "[software]" not in system and "ng update" not in system
    (tmp_path / "repo" / "pyproject.toml").write_text("")
    system, _ = prompt()
    assert "[software]" in system and "ng update" in system  # the official tools of a code project


@pytest.mark.parametrize("topic", ["software", "video", "3d", "docs", "data", "research"])
def test_a_spec_picks_its_lessons_with_topics(prompt, topic):
    system, _ = prompt(topics=[topic])
    assert f"[{topic}]\n- " in system
    assert topic == "software" or "[software]" not in system


def test_the_first_message_lists_the_expected_outputs(prompt):
    _, task = prompt(outputs=["summary.md", "charts/total.png"])
    listed = task.partition("EXPECTED OUTPUTS")[2]
    assert "- summary.md\n- charts/total.png" in listed


def test_finish_is_refused_while_an_output_is_missing_or_empty(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, checks=[], outputs=["hello.txt"])  # no checks but the outputs
    script += [
        reply([call("finish", summary="too early")]),
        reply([call("bash", command="touch hello.txt"), call("finish", summary="empty")]),
        reply([call("write_file", path="hello.txt", content="hi\n"), call("finish", summary="done")]),
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 3, "finish was accepted while hello.txt was missing or empty"
    for request in seen[1:]:
        refused = request["messages"][-1]["content"]
        assert "FINISH REFUSED" in refused and "hello.txt" in refused
    assert "hello.txt (3 bytes)" in r.stdout.partition("## Outputs")[2]  # the report lists them with their sizes


def test_the_report_marks_a_missing_output(tmp_path, fake, spec):
    script, _, _, url = fake
    update(spec, outputs=["hello.txt"])
    script += [reply([call("ask_foreman", question="Which greeting?")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "hello.txt (missing)" in r.stdout.partition("## Outputs")[2]


def test_a_staged_spec_checks_the_outputs_at_its_last_step(tmp_path, fake, spec):
    script, seen, _, url = fake
    update(spec, checks=[], outputs=["b.txt"], steps=[{"goal": "Write a.txt."}, {"goal": "Write b.txt."}])
    script += [
        reply([call("write_file", path="a.txt", content="a\n"), call("finish", summary="wrote a.txt")]),
        reply([call("finish", summary="too early")]),
        reply([call("write_file", path="b.txt", content="b\n"), call("finish", summary="wrote b.txt")]),
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STEP 2 of 2" in seen[1]["messages"][1]["content"]  # step 1 finished before b.txt existed
    assert len(seen) == 3, "the last step finished while b.txt was missing"
    assert "FINISH REFUSED" in seen[2]["messages"][-1]["content"]


def test_a_plain_folder_lists_its_files_and_reports_what_the_model_wrote(tmp_path, fake, spec):
    script, seen, _, url = fake
    folder = tmp_path / "folder"  # not a git repository
    for name in ["data.csv", "notes/plan.md", ".cache/x.txt", "node_modules/y.js"]:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("1\n")
    update(spec, repo=str(folder), checks=[])
    script += [reply([call("write_file", path="summary.md", content="hi\n"), call("finish", summary="done")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    listed = seen[0]["messages"][1]["content"].partition("PROJECT FILES")[2]
    assert "data.csv" in listed and "notes/plan.md" in listed
    assert ".cache" not in listed and "node_modules" not in listed  # hidden dirs and node_modules are skipped
    changed = r.stdout.partition("## Changed files")[2]
    assert "summary.md" in changed and "data.csv" not in changed  # only what changed since the run started


def test_a_git_repository_still_lists_its_tracked_files_and_reports_new_files(tmp_path, fake, spec):
    script, seen, _, url = fake
    for name in ["README.md", "scratch.txt"]:
        (tmp_path / "repo" / name).write_text("x\n")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path / "repo", check=True)
    script += [reply([call("write_file", path="hello.txt", content="hi\n"), call("finish", summary="done")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    listed = seen[0]["messages"][1]["content"].partition("PROJECT FILES (git)")[2]
    assert "README.md" in listed and "scratch.txt" not in listed  # git's list: tracked files only
    assert "new files: hello.txt" in r.stdout.partition("## Changed files")[2]


def test_numbers_use_a_decimal_point_unless_the_spec_sets_the_locale(monkeypatch):
    monkeypatch.setenv("LC_NUMERIC", "it_IT.UTF-8")  # a locale with decimal commas
    assert task_env()["LC_NUMERIC"] == "C"
    assert task_env({"LC_NUMERIC": "de_DE.UTF-8"})["LC_NUMERIC"] == "de_DE.UTF-8"


@pytest.mark.parametrize("pillow", [True, False])
def test_view_image_shows_several_images_side_by_side(tmp_path, fake, spec, monkeypatch, pillow):
    image = pytest.importorskip("PIL.Image")
    script, seen, _, url = fake
    image.new("RGB", (40, 30), "red").save(tmp_path / "repo" / "a.png")
    image.new("RGB", (60, 30), "blue").save(tmp_path / "repo" / "b.png")
    if not pillow:  # Hank on a machine without Pillow
        (tmp_path / "nopil" / "PIL").mkdir(parents=True)
        (tmp_path / "nopil" / "PIL" / "__init__.py").write_text("raise ImportError('No module named PIL')")
        monkeypatch.setenv("PYTHONPATH", str(tmp_path / "nopil"))
    update(spec, checks=[])
    script += [
        reply([call("view_image", path="a.png", more_paths=["b.png"])]),
        reply([call("finish", summary="compared")]),
    ]
    r = hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", "sandbox": False, "vision": True})
    assert r.returncode == 0, r.stdout + r.stderr
    parts = seen[1]["messages"][-1]["content"]
    assert isinstance(parts, list), f"no image message after view_image: {parts}"
    (picture,) = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]  # one picture for both
    text = " ".join(p["text"] for p in parts if p["type"] == "text")
    width = image.open(io.BytesIO(base64.b64decode(picture.partition(",")[2]))).width
    if pillow:
        assert 100 <= width <= 120 and "b.png" in text  # a.png and b.png side by side
    else:
        assert width == 40 and "Pillow" in text  # only a.png, and the model is told why


PNG_1X1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="


def test_without_the_sandbox_view_image_finds_an_image_in_the_real_tmp(tmp_path, fake, spec):
    script, seen, _, url = fake
    folder = Path(tempfile.mkdtemp(dir="/tmp"))  # where a command run without the sandbox writes (pytest's tmp_path
    frame = folder / "frame.png"  # is elsewhere on macOS)
    frame.write_bytes(base64.b64decode(PNG_1X1))
    update(spec, checks=[])
    script += [reply([call("view_image", path=str(frame))]), reply([call("finish", summary="looked")])]
    r = hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", "sandbox": False, "vision": True})
    assert r.returncode == 0, r.stdout + r.stderr
    results = [m["content"] for m in seen[1]["messages"] if m["role"] == "tool"]
    shutil.rmtree(folder)
    assert results[-1].startswith("OK"), results[-1]
