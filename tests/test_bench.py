"""bench/run.py runs the benchmark's tasks with a given hank, each in a fresh work dir, and records the results."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

RUN_PY = Path(__file__).resolve().parents[1] / "bench" / "run.py"

# `run SPEC` writes the goal's last word into out.txt, `stats --json ID` prints a row; every call is logged
FAKE_HANK = """#!{python}
import json, sys
from pathlib import Path

import yaml

here = Path(__file__).parent
args = sys.argv[1:]
spec = yaml.safe_load(Path(args[1]).read_text()) if args[0] == "run" else None
with open(here / "calls.log", "a") as f:
    f.write(json.dumps({{"args": args, "spec": spec}}) + "\\n")
if args[0] == "run":
    Path(spec["repo"], "out.txt").write_text(spec["goal"].split()[-1] + "\\n")
    print(f"# handyhank 20261203-120000-{{spec['title']}}: {{spec['title']}}\\nstatus: done")
else:
    row = {{"id": args[2], "model": "fake (fake-model, small)", "steps": 3, "minutes": 0.1, "finished": True}}
    print(json.dumps(row))
"""


def bench(tmp_path, tasks):
    """A bench folder with run.py and the given tasks ({name: (goal, setup lines)}), and a fake hank."""
    b = tmp_path / "bench"
    b.mkdir()
    shutil.copy(RUN_PY, b / "run.py")
    for name, (goal, setup) in tasks.items():
        t = b / name
        t.mkdir()
        (t / "setup.sh").write_text("set -e\n" + setup + "\n")
        checks = "checks:\n  - name: bench\n    cmd: bash {task}/check.sh\n"
        (t / "spec.yml").write_text(f"title: {name}\ngoal: {goal}\n" + checks)
        (t / "check.sh").write_text('grep -qx ok out.txt || { echo "FAIL: out.txt is not ok"; exit 1; }\n')
    hank = tmp_path / "hank"
    hank.write_text(FAKE_HANK.format(python=sys.executable))
    hank.chmod(0o755)
    return b, hank


def run(b, hank, *args):
    """bench/run.py with the standard library only (-S: no site-packages)."""
    cmd = [sys.executable, "-S", str(b / "run.py"), "--hank", str(hank), *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def calls(tmp_path):
    return [json.loads(line) for line in (tmp_path / "calls.log").read_text().splitlines()]


def results(b):
    (path,) = (b / "results").glob("*.jsonl")
    assert re.fullmatch(r"fake-model-\d{8}\.jsonl", path.name)
    return [json.loads(line) for line in path.read_text().splitlines()]


SEED = 'mkdir -p "$1" && echo seed > "$1/seed.txt"'


def test_each_task_runs_in_a_fresh_work_dir_and_its_stats_and_checks_are_recorded(tmp_path):
    b, hank = bench(tmp_path, {"good": ("say ok", SEED), "bad": ("say no", SEED)})
    r = run(b, hank)
    assert r.returncode == 0, r.stdout + r.stderr

    specs = {c["spec"]["title"]: c["spec"] for c in calls(tmp_path) if c["args"][0] == "run"}
    assert sorted(specs) == ["bad", "good"]
    for name, spec in specs.items():
        work = Path(spec["repo"])
        assert b / "results" in work.parents and (work / "seed.txt").exists()  # made by the task's setup.sh
        assert spec["checks"][0]["cmd"] == f"bash {b / name}/check.sh"  # {task} filled in
        assert "model" not in spec
    assert specs["good"]["repo"] != specs["bad"]["repo"]
    stats = sorted(c["args"] for c in calls(tmp_path) if c["args"][0] == "stats")
    assert stats == [["stats", "--json", "20261203-120000-bad"], ["stats", "--json", "20261203-120000-good"]]

    rows = {row["task"]: row for row in results(b)}
    assert rows["good"]["passed"] is True and rows["bad"]["passed"] is False
    assert any("out.txt is not ok" in line for line in rows["bad"]["failures"])
    assert rows["good"]["steps"] == 3 and rows["good"]["model"] == "fake (fake-model, small)"
    assert rows["good"]["id"] == "20261203-120000-good"
    assert "good" in r.stdout and "bad" in r.stdout


def test_named_tasks_only_repeated_with_a_model(tmp_path):
    b, hank = bench(tmp_path, {"good": ("say ok", SEED), "bad": ("say no", SEED)})
    r = run(b, hank, "--repeat", "2", "--model", "other", "good")
    assert r.returncode == 0, r.stdout + r.stderr
    specs = [c["spec"] for c in calls(tmp_path) if c["args"][0] == "run"]
    assert [s["title"] for s in specs] == ["good", "good"]
    assert all(s["model"] == "other" for s in specs)
    assert specs[0]["repo"] != specs[1]["repo"]  # a fresh work dir for each run
    rows = results(b)
    assert [row["task"] for row in rows] == ["good", "good"] and all(row["passed"] for row in rows)


def test_a_task_whose_setup_exits_77_is_skipped_with_its_message(tmp_path):
    skip = 'echo "skip: this task needs frobnicate"; exit 77'
    b, hank = bench(tmp_path, {"good": ("say ok", SEED), "media": ("say ok", skip)})
    r = run(b, hank)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "skip: this task needs frobnicate" in r.stdout + r.stderr
    assert [c["spec"]["title"] for c in calls(tmp_path) if c["args"][0] == "run"] == ["good"]
    assert [row["task"] for row in results(b)] == ["good"]


TASKS = sorted(p for p in RUN_PY.parent.iterdir() if (p / "spec.yml").exists())


@pytest.mark.parametrize("task", TASKS, ids=lambda p: p.name)
def test_each_real_task_has_a_spec_for_the_runner_and_a_check_that_fails_on_its_untouched_setup(tmp_path, task):
    spec = yaml.safe_load((task / "spec.yml").read_text())
    assert spec["title"] == f"bench {task.name}" and "repo" not in spec  # the runner adds repo:
    assert any("{task}/check.sh" in c["cmd"] for c in spec["checks"])
    setup = subprocess.run(["bash", str(task / "setup.sh"), str(tmp_path / "w")], capture_output=True, text=True)
    if setup.returncode == 77:  # a tool the task needs is missing on this machine
        pytest.skip(setup.stdout.strip())
    assert setup.returncode == 0, setup.stdout + setup.stderr
    check = subprocess.run(["bash", str(task / "check.sh")], cwd=tmp_path / "w", capture_output=True, text=True)
    assert check.returncode != 0
    assert any(line.startswith("FAIL") for line in (check.stdout + check.stderr).splitlines())
