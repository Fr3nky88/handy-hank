"""Field fixes: a run's state from its first second, a cut reply keeps its draft, only progress resets the reading
block, and a cut read ends with the file's outline."""

import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from conftest import call, hank, reply


def update(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


def bash(command):
    return reply([call("bash", command=command)])


READ = reply([call("read_file", path="hello.txt")])
WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="done")])


def test_the_state_is_written_before_the_baseline_checks(tmp_path, fake, spec):
    script, _, _, url = fake
    found = f"glob.glob('{tmp_path}/runs/*/state.json')"
    probe = f"import glob, json; f = {found}; print(json.load(open(f[0]))['status'] if f else 'missing')"
    update(spec, checks=[{"name": "state", "cmd": f'{sys.executable} -c "{probe}" >> {tmp_path}/seen.txt'}])
    script += [FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = (tmp_path / "seen.txt").read_text().splitlines()
    assert lines[0] == "running", "state.json did not exist yet when the baseline checks ran: hank status would crash"


@pytest.mark.parametrize("git", [True, False])
def test_only_a_change_to_the_work_resets_the_reading_block(tmp_path, fake, spec, git):
    script, seen, _, url = fake
    if not git:
        shutil.rmtree(tmp_path / "repo" / ".git")
    update(spec, max_explore=2, max_steps=20)
    script += [WRITE, READ, READ, bash("true"), READ, bash("echo hi >> hello.txt"), READ, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "BLOCKED" in seen[5]["messages"][-1]["content"], "a command that changed nothing reset the block"
    assert "BLOCKED" not in seen[7]["messages"][-1]["content"], "a command that changed a file did not reset it"


def test_a_cut_reply_keeps_the_tail_of_its_reasoning(tmp_path, fake, spec):
    script, seen, _, url = fake
    cut = reply(finish="length")
    cut["choices"][0]["message"]["reasoning_content"] = "START " + "draft " * 2000 + "next: write hello.txt"
    script += [cut, WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    *_, kept, nudge = seen[1]["messages"]
    assert kept["role"] == "assistant" and kept["content"].endswith("next: write hello.txt"), kept
    assert "START" not in kept["content"] and len(kept["content"]) <= 5000, "the whole reasoning was kept"
    assert nudge["role"] == "user" and "stop analysing" in nudge["content"].lower(), nudge  # act, do not think on
    assert nudge["content"].startswith("HARNESS:"), "a message from Hank itself does not say so"


@pytest.mark.parametrize(("name", "head", "end"), [("big.py", "def f{}():", ""), ("big.js", "function f{}() {{", "}}")])
def test_a_cut_read_ends_with_the_files_outline(tmp_path, fake, spec, name, head, end):
    script, seen, _, url = fake
    body = "".join(head.format(i) + "\n" + "    x = 1\n" * 60 + end.format() + "\n" for i in range(40))
    (tmp_path / "repo" / name).write_text(body)  # 40 functions of 62 lines: f0 at line 1, f1 at 63, f39 at 2419
    script += [bash(f"cat {name}"), reply([call("read_file", path=name)]), WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    shown, read = seen[1]["messages"][-1]["content"], seen[2]["messages"][-1]["content"]
    assert re.search(r"^\s*1\b.*\bf0\b", shown, re.M) and re.search(r"^\s*63\b.*\bf1\b", shown, re.M), shown[-3000:]
    assert re.search(r"^\s*2419\b.*\bf39\b", read, re.M), "read_file showed part of the file without its outline"
    assert "sed -n" in shown and "sed -n" in read, "no hint to read only the part needed"
