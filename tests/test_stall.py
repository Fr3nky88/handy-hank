"""Stall detection: a loop in the last steps is named to the model; a loop again after that warning pauses the run."""

import json
from pathlib import Path

import pytest
import yaml
from conftest import call, events, hank, reply, run_id

from handyhank.agent import explores
from handyhank.models import PROFILES

WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="ok")])
SAME = reply([call("bash", command="git status --short")])  # succeeds, same exit code every time
FAIL = reply([call("bash", command="cat notes.txt")])  # fails: there is no notes.txt


def run(tmp_path, url, spec, **limits):
    """hank run with room for 20 steps (plus other limits in the spec) and no waits between retries."""
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "max_steps": 20, **limits}))
    return hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", "sandbox": False, "retry_waits": [0]})


def stalls(tmp_path):
    return [e["detail"] for e in events(tmp_path) if e["kind"] == "anomaly" and e["what"] == "stall"]


def test_the_same_action_with_the_same_result_four_times_is_named(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [SAME] * 4 + [WRITE, FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr  # the model changed approach after the warning: no pause
    assert seen[3]["messages"][-1]["role"] == "tool"  # three in a row are not a stall yet
    warning = seen[4]["messages"][-1]
    assert warning["role"] == "user"
    assert "git status --short" in warning["content"] and "4" in warning["content"]
    assert "foreman" in warning["content"]  # change approach, or ask the foreman
    (detail,) = stalls(tmp_path)
    assert "git status --short" in detail


def test_the_same_action_failing_three_times_is_named(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [FAIL] * 3 + [WRITE, FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[2]["messages"][-1]["role"] == "tool"
    warning = seen[3]["messages"][-1]
    assert warning["role"] == "user"
    assert "cat notes.txt" in warning["content"] and "3" in warning["content"] and "foreman" in warning["content"]
    assert len(stalls(tmp_path)) == 1


def test_three_identical_replies_without_tool_calls_are_named(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply(content="I will think about it first.", finish="stop")] * 3 + [WRITE, FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "foreman" not in seen[2]["messages"][-1]["content"]  # two are not a monologue yet
    assert "foreman" in seen[3]["messages"][-1]["content"]
    assert len(stalls(tmp_path)) == 1


def test_ping_pong_between_two_actions_is_named(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([call("glob", pattern="*.txt")]), reply([call("glob", pattern="*.md")])] * 3 + [WRITE, FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[5]["messages"][-1]["role"] == "tool"
    warning = seen[6]["messages"][-1]
    assert warning["role"] == "user" and "*.txt" in warning["content"] and "*.md" in warning["content"]
    assert len(stalls(tmp_path)) == 1


def test_a_varied_run_is_not_flagged(tmp_path, fake, spec):
    script, seen, _, url = fake
    test = reply([call("bash", command="test -f hello.txt")])
    read = reply([call("read_file", path="hello.txt")])
    checks = reply([call("run_checks")])
    script += [test, read, test, WRITE, test, checks, read, checks, FINISH]  # repeats, but never a loop
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert stalls(tmp_path) == []
    assert [m for m in seen[-1]["messages"][2:] if m["role"] == "user"] == []  # no warning sent


def test_a_foreman_note_starts_a_new_ring(tmp_path, fake, spec):
    script, seen, before, url = fake
    script += [SAME] * 6 + [WRITE, FINISH]
    before[2] = lambda: hank(tmp_path, url, "say", run_id(tmp_path), "Keep going.")  # delivered before step 4
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert stalls(tmp_path) == []  # three, the note, three: never four in a row since the last foreman message


def test_thresholds_are_profile_knobs(tmp_path, fake, spec):
    knobs = {"stall_repeat": 4, "stall_error": 3, "stall_monologue": 3, "stall_pingpong": 6}  # OpenHands' defaults
    for profile in PROFILES.values():
        assert {k: profile[k] for k in knobs} == knobs
    script, seen, _, url = fake
    script += [SAME] * 2 + [WRITE, FINISH]
    r = run(tmp_path, url, spec, stall_repeat=2)  # a spec overrides its profile's knobs
    assert r.returncode == 0, r.stdout + r.stderr
    assert "foreman" in seen[2]["messages"][-1]["content"]


def test_a_stall_after_the_warning_pauses_and_resume_continues(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [FAIL] * 4  # warned after the third failure, still failing at the fourth
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr  # a pause the foreman can resume, not a failure
    st = json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())
    assert st["status"] == "needs_input" and st["question_kind"] == "stall" and st["step"] == 4
    assert "cat notes.txt" in st["question"]  # the question names the loop and the last actions
    assert st["question"] in r.stdout and "hank resume" in r.stdout

    script += [WRITE, FINISH]
    answer = "There is no notes.txt: write hello.txt."
    r = hank(tmp_path, url, "resume", run_id(tmp_path), answer, config={"url": url, "model": "fake", "sandbox": False})
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[4]["messages"][-1] == {"role": "user", "content": "FOREMAN ANSWER:\n" + answer}
    assert len(stalls(tmp_path)) >= 1


@pytest.mark.parametrize(
    ("name", "args", "reads"),
    [
        ("read_file", {"path": "a.py"}, True),
        ("bash", {"command": "sed -n 1,20p a.py"}, True),
        ("bash", {"command": "cat a.py"}, True),
        ("bash", {"command": "cat > a.py <<EOF\nx\nEOF"}, False),
        ("bash", {"command": "sed -i s/a/b/ a.py"}, False),
        ("bash", {"command": ".venv/bin/python -m pytest -q"}, False),
    ],
)
def test_reading_through_bash_counts_as_reading(name, args, reads):
    assert explores(name, args) is reads
