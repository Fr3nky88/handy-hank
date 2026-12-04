"""Staged specs: `steps:` are shown one at a time; finishing a step restarts the conversation at the next one."""

import json
import os
from pathlib import Path

import pytest
import yaml
from conftest import call, events, hank, reply, run_id

STEPS = [
    {"goal": "Create a.txt containing a.", "checks": [{"name": "a", "cmd": "grep -q a a.txt"}]},
    {"goal": "Create b.txt containing b.\nThis second line is not shown under Next.",
     "checks": [{"name": "b", "cmd": "grep -q b b.txt"}]},
]  # fmt: skip
ALL = {"name": "all", "cmd": "cat a.txt b.txt"}  # the spec's own check: run only when the last step finishes


def staged(spec, **extra):
    path = Path(spec)
    data = {**yaml.safe_load(path.read_text()), "goal": "Write two files.", "steps": STEPS, "checks": [ALL], **extra}
    path.write_text(yaml.safe_dump(data))


def write(name, text, then=()):
    return reply([call("write_file", path=name, content=text), *then])


def finish(summary):
    return call("finish", summary=summary)


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def test_finishing_a_step_restarts_the_conversation_at_the_next_step(tmp_path, fake, spec):
    script, seen, _, url = fake
    staged(spec)
    script += [write("a.txt", "a\n", [finish("wrote a.txt")]), write("b.txt", "b\n"), reply([finish("wrote b.txt")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr

    first = seen[0]["messages"][1]["content"]
    assert "Write two files." in first and "STEP 1 of 2" in first and "Create a.txt containing a." in first
    assert "Next:" in first and "Create b.txt containing b." in first and "second line" not in first
    assert "grep -q a a.txt" in first and "grep -q b b.txt" not in first  # the checks of this step only

    restarted = seen[1]["messages"]
    assert [m["role"] for m in restarted] == ["system", "user"]  # the old tool messages are gone
    assert restarted[0] == seen[0]["messages"][0]
    text = restarted[1]["content"]
    assert "Write two files." in text and "STEP 2 of 2" in text and "Create b.txt containing b." in text
    assert "Done:" in text and text.index("Done:") < text.index("wrote a.txt")
    assert "Next:" not in text
    assert "grep -q b b.txt" in text and "cat a.txt b.txt" in text  # the last step: its checks and the spec's

    assert [e["summary"] for e in events(tmp_path) if e["kind"] == "step_done"] == ["wrote a.txt"]
    st = state(tmp_path)
    assert st["status"] == "done" and st["summary"] == "wrote b.txt"
    assert st["step"] == 4  # the run's step counter keeps counting across steps


def test_a_finish_that_closes_a_step_is_a_step_of_the_run(tmp_path, fake, spec):
    script, _, _, url = fake
    staged(spec)
    script += [write("a.txt", "a\n", [finish("wrote a.txt")]), write("b.txt", "b\n", [finish("wrote b.txt")])]
    assert hank(tmp_path, url, "run", spec).returncode == 0
    steps = [(e["tool"], e["result"]) for e in events(tmp_path) if e["kind"] == "step"]
    assert steps[1] == ("finish", "next step") and steps[3] == ("finish", "finished")
    stats = json.loads(hank(tmp_path, url, "stats", "--json").stdout)
    assert stats["steps"] == 4 and stats["tools"] == {"write_file": 2, "finish": 2}


def test_a_failing_step_check_refuses_finish(tmp_path, fake, spec):
    script, seen, _, url = fake
    staged(spec)
    script += [reply([finish("too early")]), write("a.txt", "a\n", [finish("wrote a.txt")])]
    script += [reply([finish("too early")]), write("b.txt", "b\n", [finish("wrote b.txt")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr

    refused = seen[1]["messages"][-1]["content"]
    assert "FINISH REFUSED" in refused and "[a] FAILED" in refused and "[all]" not in refused
    assert seen[1]["messages"][1]["content"] == seen[0]["messages"][1]["content"]  # still step 1
    assert "STEP 2 of 2" in seen[2]["messages"][1]["content"]
    refused = seen[3]["messages"][-1]["content"]  # the last step runs its own checks and the spec's
    assert "FINISH REFUSED" in refused and "[b] FAILED" in refused and "[all] FAILED" in refused
    assert [e["summary"] for e in events(tmp_path) if e["kind"] == "step_done"] == ["wrote a.txt"]


def test_a_finished_step_counts_as_progress_for_the_budget(tmp_path, fake, spec):
    script, seen, _, url = fake
    staged(spec, max_steps=2)  # step 1 ends with the first segment; the checks of step 2 have not improved yet
    script += [write("a.txt", "a\n", [finish("wrote a.txt")]), write("b.txt", "b\n", [finish("wrote b.txt")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [e["segment"] for e in events(tmp_path) if e["kind"] == "budget"] == [2]
    assert "STEP 2 of 2" in seen[1]["messages"][1]["content"]


def test_a_spec_without_steps_works_as_before(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([finish("too early")]), write("hello.txt", "hi\n"), reply([finish("wrote hello.txt")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STEP" not in seen[0]["messages"][1]["content"]
    assert "FINISH REFUSED" in seen[1]["messages"][-1]["content"]
    assert len(seen[2]["messages"]) > 2  # one conversation from start to end
    assert not [e for e in events(tmp_path) if e["kind"] == "step_done"]
    assert "step 1 of" not in r.stdout.lower()


def test_status_report_and_watch_show_the_step_and_a_paused_staged_run_resumes(tmp_path, fake, spec):
    script, seen, _, url = fake
    staged(spec)
    script += [
        write("a.txt", "a\n", [finish("wrote a.txt")]),
        reply([call("ask_foreman", question="What goes in b.txt?")]),
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "step 2 of 2" in r.stdout.lower()  # the report
    rid = run_id(tmp_path)
    status = hank(tmp_path, url, "status", rid)
    assert status.returncode == 0, status.stdout + status.stderr
    assert "step 2 of 2" in status.stdout.lower()
    watch = hank(tmp_path, url, "watch", rid)
    assert "step 1 of 2 done: wrote a.txt" in watch.stdout.lower()

    script += [write("b.txt", "b\n", [finish("wrote b.txt")])]
    r = hank(tmp_path, url, "resume", rid, "The letter b.")
    assert r.returncode == 0, r.stdout + r.stderr
    resumed = seen[2]["messages"]
    assert "STEP 2 of 2" in resumed[1]["content"] and len(resumed) == 4  # system, step 2, ask_foreman, answer
    assert resumed[-1] == {
        "role": "tool",
        "tool_call_id": "call-ask_foreman",
        "content": "FOREMAN ANSWER:\nThe letter b.",
    }


def test_a_staged_spec_needs_no_goal_of_its_own(tmp_path, fake, spec):
    script, seen, _, url = fake
    staged(spec, goal=None)
    script += [write("a.txt", "a\n", [finish("wrote a.txt")]), write("b.txt", "b\n"), reply([finish("wrote b.txt")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STEP 1 of 2" in seen[0]["messages"][1]["content"]


@pytest.mark.parametrize(
    "text, says",
    [
        ("goal: g\nchecks:\n  - name: a\n    cmd: grep -q x: y\n", "not valid YAML"),  # an unquoted ': '
        ("title: no goal\n", "needs a goal"),
        ("steps:\n  - checks: []\n", "needs a goal"),
        ("goal: g\nchecks:\n  - grep -q hi hello.txt\n", "needs a name and a cmd"),  # an agent wrote it so
        ("steps:\n  - goal: a\n    checks: [{name: x}]\n", "needs a name and a cmd"),
    ],
)
def test_a_wrong_spec_is_refused_with_what_to_fix_and_no_run(tmp_path, fake, text, says):
    path = tmp_path / "bad.yml"
    path.write_text(text)
    r = hank(tmp_path, fake[3], "run", str(path))
    assert r.returncode != 0 and says in r.stderr and "Traceback" not in r.stderr
    assert not (tmp_path / "runs").exists() or not os.listdir(tmp_path / "runs")
