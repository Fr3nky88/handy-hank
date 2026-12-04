"""Runs that do not fail: model-server errors are retried, then pause; Ctrl-C and SIGTERM pause; resume continues."""

import itertools
import json
import signal
import socket
import time

from conftest import call, hank, reply, run_id

WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="ok")])


def config(url, **extra):
    """The test config, with no waits between retries."""
    return {"url": url, "model": "fake", "sandbox": False, "retry_waits": [0, 0, 0], **extra}


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def answered(messages):
    """True when the tool messages right after each assistant message answer exactly its tool calls."""
    for i, m in enumerate(messages):
        if m["role"] == "assistant":
            results = itertools.takewhile(lambda n: n["role"] == "tool", messages[i + 1 :])
            if sorted(n["tool_call_id"] for n in results) != sorted(c["id"] for c in m.get("tool_calls", [])):
                return False
    return True


def test_server_errors_are_retried(tmp_path, fake, spec):
    script, seen, before, url = fake
    script += ["close", 500, WRITE, WRITE, FINISH]  # connection dropped, server error, timeout, then answers
    before[2] = lambda: time.sleep(2)  # longer than the request timeout
    r = hank(tmp_path, url, "run", spec, config=config(url, timeout=1))
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 5  # three retries of the first request, then the next turn
    assert seen[3]["messages"] == seen[0]["messages"]  # a retry sends the same request
    assert (tmp_path / "repo" / "hello.txt").read_text() == "hi\n"


def test_a_server_that_stays_down_pauses_and_resume_continues(tmp_path, fake, spec):
    script, seen, _, url = fake
    with socket.socket() as s:  # a port nobody listens on: connection refused
        s.bind(("127.0.0.1", 0))
        down = f"http://127.0.0.1:{s.getsockname()[1]}/v1/chat/completions"
    r = hank(tmp_path, down, "run", spec, config=config(down))
    assert r.returncode == 3, r.stdout + r.stderr  # a pause the foreman can resume, not a failure
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "error"
    assert "refused" in st["question"].lower()
    assert "MODEL SERVER ERROR" in r.stdout and "hank resume" in r.stdout

    script += [WRITE, FINISH]  # the server is back
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "The server is back.", config=config(url))
    assert r.returncode == 0, r.stdout + r.stderr
    msgs = seen[0]["messages"]
    assert msgs[-1] == {"role": "user", "content": "FOREMAN ANSWER:\nThe server is back."}
    assert answered(msgs)


def test_a_client_error_pauses_at_once(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [400]  # no retry (the same request gets the same answer), but a pause: LM Studio sends 400 on a crash
    r = hank(tmp_path, url, "run", spec, config=config(url))
    assert r.returncode == 3, r.stdout + r.stderr
    assert len(seen) == 1
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "error" and "400" in st["question"]


def test_ctrl_c_during_a_model_request_pauses(tmp_path, fake, spec):
    script, seen, before, url = fake
    script += [reply([call("grep", pattern="*")])]
    procs = []
    before[0] = lambda: procs[0].send_signal(signal.SIGINT)  # Ctrl-C while the model is answering
    procs.append(hank(tmp_path, url, "run", spec, config=config(url), background=True))
    out, err = procs[0].communicate(timeout=60)
    assert procs[0].returncode == 3, out + err
    assert "INTERRUPTED" in out
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "interrupted"

    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Go on.", config=config(url))
    assert r.returncode == 0, r.stdout + r.stderr
    msgs = seen[1]["messages"]
    assert msgs[-1] == {"role": "user", "content": "FOREMAN ANSWER:\nGo on."}
    assert answered(msgs)


def test_sigterm_during_a_tool_call_pauses_with_a_valid_conversation(tmp_path, fake, spec):
    script, seen, _, url = fake
    # two calls in one reply; the first sends SIGTERM to hank (its parent) and is still running when it arrives
    script += [reply([call("bash", command="kill -TERM $PPID; exec sleep 5"), call("grep", pattern="*")])]
    r = hank(tmp_path, url, "run", spec, config=config(url))
    assert r.returncode == 3, r.stdout + r.stderr
    assert "INTERRUPTED" in r.stdout
    st = state(tmp_path)
    assert st["status"] == "needs_input" and st["question_kind"] == "interrupted"

    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Go on.", config=config(url))
    assert r.returncode == 0, r.stdout + r.stderr
    msgs = seen[1]["messages"]
    assert answered(msgs)  # both calls have a result: the conversation stays valid
    assert msgs[-1] == {"role": "user", "content": "FOREMAN ANSWER:\nGo on."}


def test_a_busy_server_429_is_retried(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [429, WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec, config=config(url))
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 3


def test_a_run_killed_without_a_pause_can_be_resumed(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([call("bash", command="kill -KILL $PPID")])]  # like kill -9 or a closed session: no pause written
    r = hank(tmp_path, url, "run", spec, config=config(url))
    assert r.returncode == -signal.SIGKILL, r.stdout + r.stderr
    assert state(tmp_path)["status"] == "running"  # what the dead process left behind
    status = hank(tmp_path, url, "status", run_id(tmp_path), config=config(url)).stdout
    assert "interrupted" in status, status

    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "Go on.", config=config(url))
    assert r.returncode == 0, r.stdout + r.stderr
    assert answered(seen[1]["messages"]) and state(tmp_path)["status"] == "done"
