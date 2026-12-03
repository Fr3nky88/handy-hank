"""Judge checks: a fresh request to a model that answers PASS or FAIL on the spec's criteria, looking at the files."""

import json
from pathlib import Path

import pytest
import yaml
from conftest import call, events, hank, reply, run_id

from handyhank.tools import run_checks

CRITERIA = "The file greets the reader by name."
GOAL = "Create hello.txt containing hi."  # the conftest spec's goal: the judge must not see the conversation


def update(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


def judged(spec, files=("hello.txt",), criteria=CRITERIA, **extra):
    checks = [{"name": "file", "cmd": "grep -q hi hello.txt"}, {"name": "greeting", "judge": criteria, "files": files}]
    update(spec, checks=checks, **extra)


def write(content):
    return reply([call("write_file", path="hello.txt", content=content)])


FINISH = reply([call("finish", summary="done")])
ASK = reply([call("ask_foreman", question="what now?")])


def judge_events(tmp_path):
    return [e for e in events(tmp_path) if e["kind"] == "judge"]


def test_a_passing_judge_accepts_the_finish_and_sees_only_the_criteria_and_the_files(tmp_path, fake, spec):
    script, seen, _, url = fake
    judged(spec)
    script += [write("hi Ann\n"), FINISH, reply(content="It greets Ann by name.\n\n**VERDICT: PASS**")]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 3, "the judge made no request, or more than one"
    assert CRITERIA in seen[0]["messages"][1]["content"], "the first message does not show the judge's criteria"
    judge = seen[2]
    assert [m["role"] for m in judge["messages"]] == ["system", "user"], "the judge request is not a fresh one"
    text = json.dumps(judge["messages"])
    assert CRITERIA in text and "hi Ann" in text, "the criteria or the file's text are missing"
    assert GOAL not in text, "the judge saw the run's conversation"
    assert judge["temperature"] == 0 and not judge.get("tools")
    (e,) = judge_events(tmp_path)
    assert e["verdict"] == "PASS" and e["prompt_tokens"] == 100 and e["completion_tokens"] == 10 and "secs" in e
    row = json.loads(hank(tmp_path, url, "stats", "--json").stdout)
    assert row["judge_tokens"] == 110 and row["requests"] == 2, "the judge's tokens are not counted apart"
    shown = hank(tmp_path, url, "watch", run_id(tmp_path)).stdout
    assert "greeting" in shown and "PASS" in shown, "hank watch does not show the judge"


def test_a_failing_judge_refuses_the_finish_with_its_reason(tmp_path, fake, spec):
    script, seen, _, url = fake
    judged(spec)
    script += [write("hi\n"), FINISH, reply(content="Nobody is named.\nVERDICT: FAIL")]
    script += [write("hi Ann\n"), FINISH, reply(content="Ann is greeted.\nVERDICT: PASS")]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 6
    refused = seen[3]["messages"][-1]["content"]
    assert "FINISH REFUSED" in refused and "Nobody is named." in refused, refused
    assert "hi Ann" in json.dumps(seen[5]["messages"]), "the second judge did not see the fixed file"
    assert [e["verdict"] for e in judge_events(tmp_path)] == ["FAIL", "PASS"]


def test_a_reply_without_a_verdict_fails_with_its_tail(tmp_path, fake, spec):
    script, seen, _, url = fake
    judged(spec)
    script += [write("hi Ann\n"), FINISH, reply(content="Looks fine to me."), ASK]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    refused = seen[3]["messages"][-1]["content"]
    assert "FINISH REFUSED" in refused and "Looks fine to me." in refused, refused
    assert [e["verdict"] for e in judge_events(tmp_path)] == ["FAIL"]


def test_an_image_reaches_the_judge_as_a_picture(tmp_path, fake, spec):
    image = pytest.importorskip("PIL.Image")
    script, seen, _, url = fake
    image.new("RGB", (40, 30), "red").save(tmp_path / "repo" / "chart.png")
    judged(spec, files=["chart.png"], criteria="The chart is red.")
    script += [write("hi\n"), FINISH, reply(content="It is red.\nVERDICT: PASS")]
    r = hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", "sandbox": False, "vision": True})
    assert r.returncode == 0, r.stdout + r.stderr
    parts = seen[2]["messages"][1]["content"]
    assert isinstance(parts, list), f"the judge request has no picture: {parts}"
    assert [p for p in parts if p["type"] == "image_url" and p["image_url"]["url"].startswith("data:image/")]


def test_judges_are_skipped_while_another_check_fails(tmp_path, fake, spec):
    script, seen, _, url = fake
    judged(spec)
    script += [FINISH, ASK]  # hello.txt is missing: the file check fails
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    assert len(seen) == 2, "a judge request was made while a command check failed"
    assert "[greeting] SKIPPED: other checks fail" in seen[1]["messages"][-1]["content"]
    assert judge_events(tmp_path) == []


def test_a_failing_judge_does_not_skip_the_next_one(tmp_path):
    spec = {"checks": [{"name": "a", "judge": "first"}, {"name": "b", "judge": "second"}]}
    ok, text, score = run_checks(spec, str(tmp_path), judge=lambda c: (c["name"] == "b", "looked"))
    assert not ok and score == 0
    assert "[a] FAILED (judge): looked" in text and "[b] OK (judge): looked" in text, text


@pytest.mark.parametrize("where", ["spec", "config"])
def test_judge_model_picks_another_configured_model(tmp_path, fake, spec, where):
    script, seen, _, url = fake
    models = {"worker": {"url": url, "model": "fake"}, "strict": {"url": url, "model": "fake-judge"}}
    config = {"models": models, "default_model": "worker", "sandbox": False}
    if where == "config":
        config["judge_model"] = "strict"
        judged(spec)
    else:
        judged(spec, judge_model="strict")
    script += [write("hi Ann\n"), FINISH, reply(content="VERDICT: PASS")]
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [s["model"] for s in seen] == ["fake", "fake", "fake-judge"]


@pytest.mark.parametrize(("file", "says"), [("notes.txt", "missing"), ("chart.png", "vision")])
def test_a_missing_file_or_an_image_without_vision_fails_with_no_request(tmp_path, fake, spec, file, says):
    script, seen, _, url = fake
    (tmp_path / "repo" / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")  # the model has no vision in this config
    judged(spec, files=[file])
    script += [write("hi Ann\n"), FINISH, ASK]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    assert len(seen) == 3, "a judge request was made"
    refused = seen[2]["messages"][-1]["content"]
    assert "FINISH REFUSED" in refused and file in refused and says in refused, refused
    assert judge_events(tmp_path) == []
