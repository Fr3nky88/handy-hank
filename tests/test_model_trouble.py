"""When the model is the problem: a smaller reply cap after a cut, a pause after two cuts, a diagnosis in pauses."""

import json
from pathlib import Path

import yaml
from conftest import call, events, hank, reply, run_id

from handyhank.models import PROFILES

CUT = reply(content="thinking...", finish="length", completion=500)  # cut at the reply limit, no tool call
WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="ok")])
OUTSIDE = reply([call("write_file", path="/nonexistent-dir/x.txt", content="x")])  # refused: not a work folder
NOT_FOUND = reply([call("bash", command="nosuchprogram --version")])  # rc=127, "command not found"
CONFIG = {"sandbox": False, "retry_waits": [0]}


def run(tmp_path, url, spec, **limits):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), "max_steps": 20, **limits}))
    return hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", **CONFIG})


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def end(tmp_path):
    return [e for e in events(tmp_path) if e["kind"] == "end"][-1]


def test_two_cut_replies_pause_with_a_quarter_of_the_room_for_the_second(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [CUT, CUT]
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr  # a pause, not a failure
    assert len(seen) == 2 and seen[1]["max_tokens"] == seen[0]["max_tokens"] // 4
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "model"
    assert "2 replies" in st["question"] and "cut" in st["question"]
    assert st["cuts"] == 2


def test_a_cut_then_a_tool_call_restores_the_full_room(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [CUT, WRITE, FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[1]["max_tokens"] == seen[0]["max_tokens"] // 4
    assert seen[2]["max_tokens"] == seen[0]["max_tokens"]
    assert [e for e in events(tmp_path) if e["kind"] == "end"][-1]["status"] == "done"


def test_stall_cuts_is_a_profile_knob_that_the_spec_overrides(tmp_path, fake, spec):
    assert all(p["stall_cuts"] == 2 for p in PROFILES.values())
    script, seen, _, url = fake
    script += [CUT, CUT, WRITE, FINISH]
    r = run(tmp_path, url, spec, stall_cuts=3)
    assert r.returncode == 0, r.stdout + r.stderr  # two cuts are not enough to pause


def test_the_diagnosis_names_the_model_after_cuts(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [CUT, CUT]
    run(tmp_path, url, spec)
    lines = state(tmp_path)["question"].splitlines()
    cause = next(x for x in lines if x.startswith("LIKELY CAUSE:"))
    assert "model" in cause
    assert any(x.startswith("OPTIONS:") and "hank resume" in x for x in lines)
    assert end(tmp_path)["cause"] == "model"


def test_the_diagnosis_names_the_environment_when_a_program_is_missing(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [NOT_FOUND] * 4  # warned at the third, still failing at the fourth: a stall pause
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr
    st = state(tmp_path)
    assert st["question_kind"] == "stall"
    lines = st["question"].splitlines()
    cause = next(x for x in lines if x.startswith("LIKELY CAUSE:"))
    assert "environment" in cause and "rc=127" in cause
    assert any(x.startswith("OPTIONS:") and "install" in x for x in lines)
    assert end(tmp_path)["cause"] == "environment"


def test_the_diagnosis_names_the_spec_when_the_same_check_fails_at_each_finish(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [FINISH] * 3  # refused each time: the checks want hello.txt
    r = run(tmp_path, url, spec, max_steps=3)
    assert r.returncode == 3, r.stdout + r.stderr
    st = state(tmp_path)
    assert st["question_kind"] == "budget"
    lines = st["question"].splitlines()
    cause = next(x for x in lines if x.startswith("LIKELY CAUSE:"))
    assert "spec" in cause and "file" in cause  # the failing check is named
    assert any(x.startswith("OPTIONS:") and "checks" in x for x in lines)
    assert end(tmp_path)["cause"] == "spec"


def test_a_pause_that_is_not_about_the_model_has_no_diagnosis(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [reply([call("ask_foreman", question="Which file?")])]
    run(tmp_path, url, spec)
    st = state(tmp_path)
    assert "LIKELY CAUSE" not in st["question"]
    assert end(tmp_path).get("cause") is None


def test_a_write_outside_the_work_folders_names_the_spec_not_the_environment(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [OUTSIDE] * 4  # warned at the third, still refused at the fourth: a stall pause
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr
    st = state(tmp_path)
    cause = next(x for x in st["question"].splitlines() if x.startswith("LIKELY CAUSE:"))
    assert "spec" in cause and "outside" in cause
    assert end(tmp_path)["cause"] == "spec"


def test_a_run_resumed_after_a_pause_ends_without_the_old_cause(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [CUT, CUT, WRITE, FINISH]
    run(tmp_path, url, spec)
    assert end(tmp_path)["cause"] == "model"
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Go on.", config={"url": url, "model": "fake", **CONFIG})
    assert r.returncode == 0, r.stdout + r.stderr
    assert end(tmp_path)["status"] == "done" and end(tmp_path)["cause"] is None
