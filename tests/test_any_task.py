"""Any task, not only code: a generic system prompt, lessons by topic, declared outputs checked at finish."""

import argparse
from pathlib import Path

import pytest
import yaml
from conftest import call, hank, reply

from handyhank import cli, config, prompts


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
        cli.cmd_run(argparse.Namespace(spec=spec))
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
