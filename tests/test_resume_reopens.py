"""`hank resume` on a finished run: the foreman's review sends it back to work instead of the foreman fixing it. The
answer reaches the model as a FOREMAN REVIEW message, the run gets one more segment of steps, and its next finish runs
the checks again and ends it again. The self review is not asked a second time. A failed run is still refused."""

import json

from conftest import call, events, hank, reply, run_id

FINISH = reply([call("finish", summary="ok")])
NOTE = "hello.txt must also say hi again"


def write(text):
    return reply([call("write_file", path="hello.txt", content=text)])


def state_path(tmp_path):
    return tmp_path / "runs" / run_id(tmp_path) / "state.json"


def state(tmp_path):
    return json.loads(state_path(tmp_path).read_text())


def finished_run(tmp_path, url, spec, script):
    script += [write("hi\n"), FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0 and state(tmp_path)["status"] == "done", r.stdout + r.stderr
    return run_id(tmp_path)


def test_a_finished_run_reopens_with_the_review(tmp_path, fake, spec):
    script, seen, _, url = fake
    rid = finished_run(tmp_path, url, spec, script)
    script += [write("hi\nhi again\n"), FINISH]
    r = hank(tmp_path, url, "resume", rid, NOTE)
    assert r.returncode == 0, r.stdout + r.stderr
    st = state(tmp_path)
    assert st["status"] == "done" and st["segment"] == 2, (st["status"], st["segment"])
    note = seen[2]["messages"][-1]  # the first request after the resume
    assert note["role"] == "user" and note["content"].startswith("FOREMAN REVIEW"), note
    assert "finish" in note["content"].splitlines()[0] and note["content"].endswith("\n" + NOTE), note
    assert seen[2]["messages"][-2]["role"] == "tool", "the finished run's last call keeps its result"
    assert (tmp_path / "repo" / "hello.txt").read_text() == "hi\nhi again\n"
    assert [e["status"] for e in events(tmp_path) if e["kind"] == "end"] == ["done", "done"]


def test_the_reopened_run_must_pass_the_checks_again(tmp_path, fake, spec):
    script, seen, _, url = fake
    rid = finished_run(tmp_path, url, spec, script)
    script += [write("bye\n"), FINISH, write("hi\n"), FINISH]
    r = hank(tmp_path, url, "resume", rid, NOTE)
    assert r.returncode == 0, r.stdout + r.stderr
    refused = seen[4]["messages"][-1]  # the result of the finish after "bye"
    assert refused["role"] == "tool" and refused["content"].startswith("FINISH REFUSED"), refused
    assert state(tmp_path)["status"] == "done"


def test_the_self_review_is_not_asked_again(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [write("hi\n"), FINISH, FINISH]  # the first finish gets the self review, the second ends the run
    config = {"url": url, "model": "fake", "sandbox": False, "self_review": True}
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0 and state(tmp_path)["status"] == "done", r.stdout + r.stderr
    script += [write("hi\nhi again\n"), FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), NOTE, config=config)
    assert r.returncode == 0 and state(tmp_path)["status"] == "done", r.stdout + r.stderr
    assert len([e for e in events(tmp_path) if e["kind"] == "self_review"]) == 1


def test_a_failed_run_is_still_refused(tmp_path, fake, spec):
    script, seen, _, url = fake
    finished_run(tmp_path, url, spec, script)
    st = state(tmp_path)
    st["status"] = "failed"
    state_path(tmp_path).write_text(json.dumps(st))
    sent = len(seen)
    r = hank(tmp_path, url, "resume", run_id(tmp_path), NOTE)
    assert r.returncode != 0 and "not waiting for an answer (status: failed)" in r.stderr, r.stdout + r.stderr
    assert len(seen) == sent
