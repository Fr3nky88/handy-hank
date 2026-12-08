"""Self review at finish (issue #17): with `self_review: true`, the first finish whose checks pass is answered with
the task's goal and the run's diff, to compare them; the next finish ends the run. Off by default; the config can
turn it on, and the spec's value wins over the config's."""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import call, events, hank, reply, run_id

FINISH = reply([call("finish", summary="done")])
HEAD = "SELF REVIEW: the checks pass. Before you finish, compare your work with the task."
CUT = "(cut at 20000 characters: read the files for the rest)"


def step(name, **args):
    return reply([call(name, **args)])


def edit(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


def results(seen):
    """The result of each step: step k's result is the last message of request k."""
    return {k: s["messages"][-1]["content"] for k, s in enumerate(seen) if k}


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def reviews(tmp_path):
    return [e for e in events(tmp_path) if e["kind"] == "self_review"]


def diff_of(review):
    """The diff part of the review, without the step counter Hank appends to every tool result."""
    diff = review[review.index("\n\nDIFF:\n") + len("\n\nDIFF:\n") :]
    return re.sub(r"\n\n\[step \d+ of \d+\].*\Z", "", diff, flags=re.S)


def test_the_first_finish_that_passes_gets_the_goal_and_the_diff(tmp_path, fake, spec):
    script, seen, _, url = fake
    edit(spec, self_review=True)
    script += [
        FINISH,  # 1: refused by the checks, before any review
        step("write_file", path="hello.txt", content="hi\n"),  # 2
        FINISH,  # 3: the checks pass: the self review
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert out[1].startswith("FINISH REFUSED: checks fail"), out[1]
    review = out[3]
    assert review.startswith(HEAD), review
    assert "name the line of the diff that meets it (path:line), or fix what is missing. Then call finish again." in (
        review
    )
    assert "\n\nGOAL:\nCreate hello.txt containing hi.\n\nDIFF:\n" in review, review
    diff = diff_of(review)
    assert "hello.txt" in diff and "+hi" in diff, diff
    assert CUT not in diff
    assert len(seen) == 4 and state(tmp_path)["status"] == "done"
    (event,) = reviews(tmp_path)
    assert event["diff_chars"] == len(diff), event


def test_a_changed_file_shows_as_a_diff_against_the_start_of_the_run(tmp_path, fake, spec):
    script, seen, _, url = fake
    repo = Path(yaml.safe_load(Path(spec).read_text())["repo"])
    (repo / "app.txt").write_text("x = 1\n")
    subprocess.run(["git", "add", "app.txt"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"], cwd=repo, check=True)
    (repo / "notes.txt").write_text("written before the run\n")  # not the run's change: not in its diff
    edit(spec, self_review=True, goal="Set x to 2 in app.txt and create hello.txt containing hi.")
    script += [
        step("write_file", path="app.txt", content="x = 2\n"),  # 1
        step("write_file", path="hello.txt", content="hi\n"),  # 2
        FINISH,  # 3: the self review
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    review = results(seen)[3]
    assert review.startswith(HEAD), review
    diff = diff_of(review)
    assert "-x = 1" in diff and "+x = 2" in diff and "+hi" in diff, diff
    assert diff.index("app.txt") < diff.index("hello.txt"), diff  # the files in sorted order
    assert "notes.txt" not in diff, diff
    assert state(tmp_path)["status"] == "done"


@pytest.mark.parametrize(
    ("in_spec", "in_config", "asked"),
    [(None, None, False), (None, True, True), (False, True, False)],
    ids=["default-off", "config-on", "spec-off-wins"],
)
def test_off_by_default_the_config_turns_it_on_and_the_spec_wins(tmp_path, fake, spec, in_spec, in_config, asked):
    script, seen, _, url = fake
    if in_spec is not None:
        edit(spec, self_review=in_spec)
    config = {"url": url, "model": "fake", "sandbox": False}
    if in_config is not None:
        config["self_review"] = in_config
    script += [step("write_file", path="hello.txt", content="hi\n"), FINISH, FINISH]
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == (3 if asked else 2)
    if asked:
        assert results(seen)[2].startswith(HEAD)
    assert len(reviews(tmp_path)) == (1 if asked else 0)
    assert state(tmp_path)["status"] == "done"


def test_a_staged_spec_is_reviewed_once_at_its_last_step_with_every_goal(tmp_path, fake, spec):
    script, seen, _, url = fake
    steps = [
        {"goal": "Create a.txt containing a.", "checks": [{"name": "a", "cmd": "grep -q a a.txt"}]},
        {"goal": "Create b.txt containing b.", "checks": [{"name": "b", "cmd": "grep -q b b.txt"}]},
    ]
    edit(spec, self_review=True, goal="Write two files.", steps=steps, checks=[{"name": "all", "cmd": "cat a.txt"}])
    script += [
        step("write_file", path="a.txt", content="a\n"),  # 1
        FINISH,  # 2: step 1 done, no review: the conversation restarts at step 2
        step("write_file", path="b.txt", content="b\n"),  # 3
        FINISH,  # 4: the last step: the self review
        FINISH,  # 5: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    review = results(seen)[4]
    assert review.startswith(HEAD), review
    goal = review[review.index("\n\nGOAL:\n") : review.index("\n\nDIFF:\n")]
    assert goal == "\n\nGOAL:\nWrite two files.\n\nCreate a.txt containing a.\n\nCreate b.txt containing b.", goal
    diff = diff_of(review)
    assert "+a" in diff and "+b" in diff, diff  # the whole run, not only the last step
    assert len(seen) == 5 and len(reviews(tmp_path)) == 1
    assert state(tmp_path)["status"] == "done"


def test_a_long_diff_is_cut_with_a_note(tmp_path, fake, spec):
    script, seen, _, url = fake
    edit(spec, self_review=True)
    big = "".join(f"line {i} of a long generated file\n" for i in range(2000))  # about 66,000 characters
    script += [
        step("write_file", path="big.txt", content=big),  # 1
        step("write_file", path="hello.txt", content="hi\n"),  # 2
        FINISH,  # 3: the self review
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    diff = diff_of(results(seen)[3])
    assert diff.endswith("\n" + CUT), diff[-200:]
    assert len(diff) == 20000 + 1 + len(CUT), len(diff)
    (event,) = reviews(tmp_path)
    assert event["diff_chars"] > 60000, event  # the length before the cut
