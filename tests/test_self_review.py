"""Self review (issue #17): with `self_review: true`, once per run, when the run would end (its checks pass), the
conversation restarts with the whole task, the run's diff and a CODE REVIEW message: another worker made this change,
find what is wrong and fix it, in three parts (the task's requirements, a fixed list of edge cases, the project's
style). The next finish ends the run, with the worker's summary and the reviewer's. Off by default; the config can
turn it on, and the spec's value wins over the config's.

Why a new conversation: on sqlite-extras (2026-12-09) the model that had written the change found the late-batch case
and kept the error in 4 of 12 runs, also when asked a second time in the same conversation; a review in a new
conversation put the tests where the project keeps them and passed black in 5 of 6 runs, against 1 of 12."""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import call, events, hank, reply, run_id

FINISH = reply([call("finish", summary="done")])
HEAD = "CODE REVIEW: another worker made the change below for the task that follows, and the checks pass."
CUT = "(cut at 20000 characters: read the files for the rest)"
DIFF = "\n\nTHE CHANGE (its diff against the run's start):\n"
PARTS = (
    "You did not write it: you are its reviewer",
    '1. THE TASK: for each requirement of the task (each "must" and "do not", each item of a list), find the line',
    "2. EDGE CASES: try to break it",
    "more data than one batch, page, chunk or buffer",
    "mixed with items it does not",
    "empty input, a single item, empty or missing values",
    "each new option together with each existing option that shares its code path",
    "without the new options: the old behaviour, unchanged.",
    "every command, function or entry point that reaches the changed code",
    "One case per test: a test that mixes cases can pass while one of them fails.",
    "A case that fails is a bug to fix, unless the goal says that input must fail",
    "3. STYLE: the change must read as if the project's maintainers wrote it.",
    "the commands its CI or contributing guide runs",
    "which test file each test belongs in",
    "no duplicated code or tests",
    "Keep a test for every distinct case.",
    "Work by writing: the diff is below, so write the first test before you read more",
    "What the task asks for stays.",
)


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
    return review[review.index(DIFF) + len(DIFF) :]


def test_the_run_that_would_end_restarts_with_the_task_and_the_diff(tmp_path, fake, spec):
    script, seen, _, url = fake
    edit(spec, self_review=True)
    script += [
        FINISH,  # 1: refused by the checks, before any review
        step("write_file", path="hello.txt", content="hi\n"),  # 2
        FINISH,  # 3: the checks pass: the conversation restarts with the review
        step("finish", summary="reviewed"),  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert results(seen)[1].startswith("FINISH REFUSED: checks fail")
    first = seen[3]["messages"]
    assert [m["role"] for m in first] == ["system", "user"], "a new conversation: the system prompt and the review"
    review = first[1]["content"]
    assert review.startswith(HEAD), review[:120]
    for part in PARTS:
        assert part in review, part
    assert "Reading is blocked after 12 steps in a row that change no file of the work." in review, "the profile's"
    assert "TASK: " in review and "Create hello.txt containing hi." in review, "the whole task"
    diff = diff_of(review)
    assert "hello.txt" in diff and "+hi" in diff and CUT not in diff, diff
    st = state(tmp_path)
    assert st["status"] == "done" and st["summary"] == "done\nReview: reviewed", st["summary"]
    assert len(seen) == 4 and st["segment"] == 2, "the review gets a segment of its own"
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
        FINISH,  # 3: the review
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    review = results(seen)[3]
    assert review.startswith(HEAD), review[:120]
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


def test_a_staged_spec_is_reviewed_once_after_its_last_step_with_every_goal(tmp_path, fake, spec):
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
        FINISH,  # 4: the last step: the review
        FINISH,  # 5: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not results(seen)[2].startswith(HEAD)
    review = results(seen)[4]
    assert review.startswith(HEAD), review[:120]
    task = review[: review.index(DIFF)]
    assert re.search(r"Write two files\.\n\nCreate a\.txt containing a\.\n\nCreate b\.txt containing b\.", task), task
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
        FINISH,  # 3: the review
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    diff = diff_of(results(seen)[3])
    assert diff.endswith("\n" + CUT), diff[-200:]
    assert len(diff) == 20000 + 1 + len(CUT), len(diff)
    (event,) = reviews(tmp_path)
    assert event["diff_chars"] > 60000, event  # the length before the cut
