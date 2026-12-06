"""The static check at finish (issue #15): a run that adds errors to files it changed is refused with the
errors named; once they are fixed, finish goes on as usual. `lint: false` turns the check off."""

import json
from pathlib import Path

import yaml
from conftest import call, hank, reply, run_id

LINT = 'sh -c \'if grep -q undefined "$1"; then echo "$1:1: F821 undefined name"; exit 1; fi\' sh {file}'
FINISH = reply([call("finish", summary="done")])


def step(name, **args):
    return reply([call(name, **args)])


def no_checks(spec, **extra):
    """The spec with its checks removed and `extra` added (lint on or off)."""
    path = Path(spec)
    data = yaml.safe_load(path.read_text())
    data.pop("checks", None)
    data.update(extra)
    path.write_text(yaml.safe_dump(data))


def results(seen):
    """The result of each step: step k's result is the last message of request k."""
    return {k: s["messages"][-1]["content"] for k, s in enumerate(seen) if k}


def state_of(tmp_path):
    path = tmp_path / "runs" / run_id(tmp_path) / "state.json"
    return json.loads(path.read_text())


def test_finish_refused_by_errors_the_run_added(tmp_path, fake, spec):
    script, seen, _, url = fake
    no_checks(spec, lint={".py": LINT})
    script += [
        step("write_file", path="broken.py", content="x = undefined\n"),  # 1: progress (valid Python, lint error)
        FINISH,  # 2: refused by the static check
        step("write_file", path="broken.py", content="x = 1\n"),  # 3: fix it
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert out[2].startswith("FINISH REFUSED: the static check"), out[2]
    assert "broken.py" in out[2], out[2]
    assert state_of(tmp_path)["status"] == "done"


def test_finish_accepted_with_lint_off(tmp_path, fake, spec):
    script, seen, _, url = fake
    no_checks(spec, lint=False)
    script += [
        step("write_file", path="broken.py", content="x = undefined\n"),  # 1: progress
        FINISH,  # 2: accepted
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert not any(o.startswith("FINISH REFUSED") for o in out.values()), out
    assert state_of(tmp_path)["status"] == "done"
