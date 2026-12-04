"""`--background`: run and resume print the run id at once and go on detached; the caller follows with status or
watch."""

import json
import threading
import time

from conftest import call, hank, reply, run_id

WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="ok")])


def wait_for(tmp_path, status, seconds=30):
    """The run's state once it has this status (the run works in another process)."""
    path, st = tmp_path / "runs" / run_id(tmp_path) / "state.json", {}
    end = time.time() + seconds
    while time.time() < end:
        try:
            st = json.loads(path.read_text())
        except ValueError:  # caught while being written
            continue
        if st["status"] == status:
            return st
        time.sleep(0.2)
    raise AssertionError(f"the run is {st.get('status')}, not {status}")


def test_a_background_run_prints_its_id_at_once(tmp_path, fake, spec):
    script, _, before, url = fake
    gate = threading.Event()
    before[0] = gate.wait  # the model answers only once the caller has the id back
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "run", "--background", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip() == run_id(tmp_path)
    gate.set()
    assert wait_for(tmp_path, "done")["summary"] == "ok"
    assert (tmp_path / "repo" / "hello.txt").read_text() == "hi\n"
    assert "ok" in hank(tmp_path, url, "report", run_id(tmp_path)).stdout


def test_a_background_resume_prints_the_id_and_goes_on(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([call("ask_foreman", question="Which greeting?")])]
    assert hank(tmp_path, url, "run", spec).returncode == 3
    rid = run_id(tmp_path)
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "resume", "--background", rid, "Write hi.")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip() == rid
    wait_for(tmp_path, "done")
    assert "Write hi." in json.dumps(seen[1]["messages"][-1])


def test_a_wrong_spec_fails_before_going_to_the_background(tmp_path, fake):
    bad = tmp_path / "bad.yml"
    bad.write_text("title: no goal\n")
    r = hank(tmp_path, fake[3], "run", "--background", str(bad))
    assert r.returncode != 0 and "needs a goal" in r.stderr
