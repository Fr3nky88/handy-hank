"""Help for small models: edit feedback and guards, a bash-edit reminder, per-model request options."""

import json
import types
from pathlib import Path

import pytest
from conftest import call, hank, reply

from handyhank import config
from handyhank.tools import Toolbox


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setitem(config.CFG, "sandbox", False)
    (tmp_path / "tmp").mkdir()
    return Toolbox({}, str(tmp_path), types.SimpleNamespace(tmp=str(tmp_path / "tmp")))


def test_edit_answers_with_the_changed_lines(box, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\ny = 1\nz = 1\n")
    out = box.edit_file("a.py", "y = 1", "y = 2")
    assert out.startswith("OK")
    assert "2: y = 2" in out  # the edited region, numbered, so the model sees the result without reading again


def test_edits_that_break_parsing_are_rejected(box, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    out = box.edit_file("a.py", "x = 1", "x = (1")
    assert out.startswith("ERROR") and "SyntaxError" in out
    assert "on purpose" in out and "at run time" in out  # the way out for a test that needs a broken file
    assert (tmp_path / "a.py").read_text() == "x = 1\n"  # file untouched
    (tmp_path / "c.json").write_text('{"a": 1}\n')
    assert box.edit_file("c.json", '"a": 1', '"a": ').startswith("ERROR")
    assert box.write_file("d.yml", "a: [1, 2\n").startswith("ERROR")
    assert box.write_file("e.py", "def f():\n    return 1\n").startswith("OK")


def test_a_missed_edit_shows_the_closest_line(box, tmp_path):
    (tmp_path / "a.py").write_text("alpha = 1\nbeta = 2\n")
    out = box.edit_file("a.py", "beta = 3", "beta = 4")
    assert out.startswith("ERROR") and "2: beta = 2" in out


def models_config(url, **extra):
    return {"sandbox": False, "models": {"m": {"url": url, "model": "fake", **extra}}}


def test_extra_body_is_merged_into_every_request(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([call("write_file", path="hello.txt", content="hi\n")]), reply([call("finish", summary="ok")])]
    r = hank(tmp_path, url, "run", spec, config=models_config(url, extra_body={"reasoning_effort": "low"}))
    assert r.returncode == 0, r.stdout + r.stderr
    assert all(body["reasoning_effort"] == "low" for body in seen)


@pytest.mark.parametrize("send", [False, True])
def test_reasoning_of_the_current_chain_is_sent_back_only_when_asked(tmp_path, fake, spec, send):
    script, seen, _, url = fake
    first = reply([call("write_file", path="hello.txt", content="hi\n")])
    first["choices"][0]["message"]["reasoning_content"] = "I will write hello.txt first."
    script += [first, reply([call("finish", summary="ok")])]
    r = hank(tmp_path, url, "run", spec, config=models_config(url, send_reasoning=send))
    assert r.returncode == 0, r.stdout + r.stderr
    sent = [m for m in seen[1]["messages"] if m["role"] == "assistant"]
    assert (sent[-1].get("reasoning_content") == "I will write hello.txt first.") is send
    assert all("reasoning_content" not in m for m in seen[1]["messages"] if m["role"] != "assistant")
    assert json.dumps(seen[0]).count("reasoning_content") == 0


def test_a_call_missing_a_required_argument_is_explained(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [
        reply([call("edit_file", old="a", new="b")]),
        reply([call("write_file", path="hello.txt", content="hi\n")]),
        reply([call("finish", summary="ok")]),
    ]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    assert "edit_file is missing path; call it again with path, old, new." in seen[1]["messages"][-1]["content"]


def test_other_agents_parameter_names_are_taken(tmp_path, fake, spec):
    """Qwen4 sent Claude Code's old_string and new_string to edit_file 14 times in task 25, also after a note."""
    script, seen, _, url = fake
    Path(spec).parent.joinpath("repo", "hello.txt").write_text("ho\n")
    script += [
        reply([call("edit_file", file_path="hello.txt", old_string="ho", new_string="hi")]),  # Claude Code's names
        reply([call("edit_file", path="hello.txt", oldString="hi", newString="hi there")]),  # opencode's
        reply([call("edit_file", path="hello.txt", old_text="hi", new="x")]),  # a name no agent uses
        reply([call("finish", summary="ok")]),
    ]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    assert Path(spec).parent.joinpath("repo", "hello.txt").read_text() == "hi there\n"
    error = "edit_file is missing old; call it again with path, old, new. It takes no old_text."
    assert error in seen[3]["messages"][-1]["content"]


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_prompt_says_whether_the_terminal_is_sandboxed(monkeypatch, sandbox):
    from handyhank.prompts import system_prompt

    monkeypatch.setitem(config.CFG, "sandbox", sandbox)
    text = system_prompt({"topics": []}, "/w", "/r")
    assert ("runs in a sandbox" in text) is sandbox and ("not sandboxed" in text) is not sandbox
