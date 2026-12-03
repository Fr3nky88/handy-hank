"""Dynamic budget: when a segment's steps run out, the checks decide: improved, one more segment; else a pause."""

import json
from pathlib import Path

import yaml
from conftest import call, events, hank, reply, run_id

from handyhank.models import PROFILES

FINISH = reply([call("finish", summary="ok")])
ERRORS = {"name": "errors", "cmd": "cat errors.txt; test ! -s errors.txt"}  # prints its error lines, fails if any


def look(pattern):
    """A step that changes nothing (a different pattern each time, so the stall detector stays quiet)."""
    return reply([call("glob", pattern=pattern)])


def fix(left):
    """A step that leaves `left` error lines in errors.txt."""
    return reply([call("write_file", path="errors.txt", content="".join(f"error {i}\n" for i in range(left)))])


def run(tmp_path, url, spec, checks=(ERRORS,), **extra):
    """hank run with 2 steps per segment and three error lines to fix."""
    (tmp_path / "repo" / "errors.txt").write_text("error a\nerror b\nerror c\n")
    path = Path(spec)
    data = {**yaml.safe_load(path.read_text()), "max_steps": 2, "checks": list(checks), **extra}
    path.write_text(yaml.safe_dump({k: v for k, v in data.items() if v}))  # no checks: no `checks` key
    return hank(tmp_path, url, "run", spec)


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def budgets(tmp_path):
    return [(e["segment"], e["before"], e["after"]) for e in events(tmp_path) if e["kind"] == "budget"]


def test_improving_checks_extend_the_run_until_it_finishes(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [fix(2), look("a"), fix(1), look("b"), fix(0), FINISH]
    r = run(tmp_path, url, spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert budgets(tmp_path) == [(2, -3, -2), (3, -2, -1)]  # score: checks passing minus error lines
    extended = seen[2]["messages"][-1]
    assert extended["role"] == "user" and "budget extended: 2 more steps" in extended["content"].lower()
    assert len(seen) == 6


def test_no_improvement_pauses_and_resume_grants_a_segment(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [look("a"), look("b")]
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr  # a pause the foreman can resume, not a failure
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "budget" and st["step"] == 2
    assert "error c" in st["question"]  # the question shows the last check results
    assert st["question"] in r.stdout and "hank resume" in r.stdout
    assert budgets(tmp_path) == []

    script += [fix(0), FINISH]  # two more steps: the answer grants a whole segment
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Fix the errors.")
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen[2]["messages"][-1] == {"role": "user", "content": "FOREMAN ANSWER:\nFix the errors."}


def test_the_cap_on_segments_pauses_even_when_checks_improve(tmp_path, fake, spec):
    assert all(p["max_segments"] == 4 for p in PROFILES.values())  # a profile knob; the spec overrides it
    script, seen, _, url = fake
    script += [fix(2), look("a"), fix(1), look("b")]
    r = run(tmp_path, url, spec, max_segments=2)
    assert r.returncode == 3, r.stdout + r.stderr
    st = state(tmp_path)
    assert st["question_kind"] == "budget" and st["step"] == 4 and "error 0" in st["question"]
    assert budgets(tmp_path) == [(2, -3, -2)]


def test_without_checks_the_first_segment_ends_in_a_pause(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [look("a"), look("b")]
    r = run(tmp_path, url, spec, checks=())
    assert r.returncode == 3, r.stdout + r.stderr
    st = state(tmp_path)
    assert st["question_kind"] == "budget" and st["step"] == 2 and len(seen) == 2
    assert budgets(tmp_path) == []

    script += [FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Finish.")
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_metric_replaces_the_error_lines(tmp_path, fake, spec):
    (tmp_path / "repo" / "left.txt").write_text("3\n")
    left = {"name": "left", "cmd": "echo left $(cat left.txt); test $(cat left.txt) = 0", "metric": r"left (\d+)"}
    script, seen, _, url = fake
    script += [reply([call("write_file", path="left.txt", content="2\n")]), look("a")]  # no error lines, metric 3 -> 2
    script += [reply([call("write_file", path="left.txt", content="0\n")]), FINISH]
    r = run(tmp_path, url, spec, checks=[left])
    assert r.returncode == 0, r.stdout + r.stderr
    assert budgets(tmp_path) == [(2, -3, -2)]


def test_status_and_report_show_the_segment(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [fix(2), look("a"), look("b"), look("c")]  # segment 2 does not improve
    r = run(tmp_path, url, spec)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "segment 2" in r.stdout and "BUDGET" in r.stdout
    status = hank(tmp_path, url, "status", run_id(tmp_path))
    assert status.returncode == 0, status.stdout + status.stderr
    assert "segment 2" in status.stdout
