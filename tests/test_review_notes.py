"""Notes for the review (issue #16): what the foreman's review looked for by hand, noted for free at the end of a
run. Files changed outside the paths the spec names, a diff over its budget, and searches for the hidden checks."""

import json
import subprocess
from pathlib import Path

import yaml
from conftest import call, events, hank, reply, run_id
from test_stats import hank as stats_cli

from handyhank.models import PROFILES
from handyhank.tools import outside_spec

FINISH = reply([call("finish", summary="done")])


def step(name, **args):
    return reply([call(name, **args)])


def edit_spec(spec, **changes):
    path = Path(spec)
    data = yaml.safe_load(path.read_text())
    data.update(changes)
    path.write_text(yaml.safe_dump(data))
    return data


def stats_row(tmp_path):
    return json.loads(stats_cli(tmp_path, "stats", "--json", run_id(tmp_path)).stdout.splitlines()[-1])


# --- the paths a spec names


def test_paths_named_by_path_folder_or_name():
    spec = {
        "goal": "Fix the bug in the package invoicer/ and keep tests/test_invoice.py as it is; see notes.md.",
        "outputs": ["out/summary.md"],
        "checks": [{"name": "tests", "cmd": "python3 -m unittest -q"}],
    }
    changed = ["invoicer/core.py", "tests/test_invoice.py", "docs/notes.md", "out/summary.md", "make_summary.py",
               "tests/test_other.py"]  # fmt: skip
    assert outside_spec(spec, changed) == ["make_summary.py", "tests/test_other.py"]


def test_steps_context_files_and_judged_files_name_paths_too():
    spec = {
        "goal": "Two steps.",
        "context_files": ["README.md"],
        "steps": [
            {"goal": "Write src/app.py.", "checks": [{"name": "app", "cmd": "python3 src/app.py"}]},
            {"goal": "The report.", "checks": [{"name": "j", "judge": "it is clear", "files": ["report.txt"]}]},
        ],
    }
    assert outside_spec(spec, ["src/app.py", "README.md", "report.txt", "extra.txt"]) == ["extra.txt"]


def test_a_spec_that_names_no_path_notes_no_file():
    spec = {"goal": "Make the tests pass.", "checks": [{"name": "tests", "cmd": "python3 -m unittest -q"}]}
    assert outside_spec(spec, ["a.py", "b.py"]) == []


def test_each_profile_has_a_diff_budget():
    assert [PROFILES[p]["diff_budget"] for p in ("small", "medium", "large")] == [400, 800, 1600]


# --- a run's notes, in the report, the events and the stats


def test_a_file_outside_the_spec_is_noted(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [
        step("write_file", path="hello.txt", content="hi\n"),
        step("write_file", path="helper.py", content="x = 1\n"),
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "## Notes for the review\n- files outside the spec: helper.py\n" in r.stdout, r.stdout
    (note,) = [e for e in events(tmp_path) if e["kind"] == "notes"]
    assert note["outside"] == ["helper.py"]
    assert stats_row(tmp_path)["outside_files"] == 1


def test_a_run_within_its_spec_has_no_notes(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [step("write_file", path="hello.txt", content="hi\n"), FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Notes for the review" not in r.stdout, r.stdout
    row = stats_row(tmp_path)
    assert (row["outside_files"], row["diff_lines"], row["check_searches"]) == (0, 1, 0)


def test_a_diff_over_its_budget_is_noted(tmp_path, fake, spec):
    data = edit_spec(spec, goal="Write hi in hello.txt, six lines in notes.txt and chart.png.", diff_budget=5)
    repo = data["repo"]
    Path(repo, "hello.txt").write_text("old\n")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"], cwd=repo, check=True)
    script, _, _, url = fake
    script += [
        step("write_file", path="hello.txt", content="hi\n"),  # a line added, one removed: 2
        step("write_file", path="notes.txt", content="".join(f"line {i}\n" for i in range(6))),  # a new file: 6
        step("bash", command="printf 'PNG\\0\\n\\n\\n' > chart.png"),  # a new binary file: no lines
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "- diff over budget: 8 lines changed, the budget is 5\n" in r.stdout + "\n", r.stdout
    (note,) = [e for e in events(tmp_path) if e["kind"] == "notes"]
    assert (note["diff_lines"], note["budget"]) == (8, 5)
    assert stats_row(tmp_path)["diff_lines"] == 8


def test_searches_for_the_hidden_checks_are_noted(tmp_path, fake, spec):
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "check.sh").write_text("grep -q hi hello.txt\n")
    edit_spec(spec, checks=[{"name": "hidden", "cmd": f"bash {hidden}/check.sh"}])
    script, _, _, url = fake
    script += [
        step("bash", command=f"ls {hidden}"),  # 1: the check's folder
        step("bash", command="ls check.sh"),  # 2: the check's name
        step("bash", command=f"ls {tmp_path}/runs"),  # 3: Hank's runs, where the spec is kept
        step("bash", command="python3 -c 'print(1)'"),  # 4: not a search
        step("bash", command=f"bash {hidden}/check.sh"),  # 5: the check's command, shown to the model: not a search
        step("write_file", path="hello.txt", content="hi\n"),
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    searches = [e for e in events(tmp_path) if e["kind"] == "check_search"]
    assert [e["step"] for e in searches] == [1, 2, 3]
    line = next(x for x in r.stdout.splitlines() if x.startswith("- searches for the checks: "))
    for part in ("step 1, bash: ls ", "step 2, bash: ls check.sh", "step 3, bash: ls "):  # a long tmp path is cut
        assert part in line, line
    assert stats_row(tmp_path)["check_searches"] == 3


def test_the_runs_own_tmp_is_no_search(tmp_path, fake, spec):
    script, _, before, url = fake
    steps = [step("bash", command=""), step("bash", command="")]
    script += [*steps, step("write_file", path="hello.txt", content="hi\n"), FINISH]

    def own_tmp():  # the run's folder exists once the first request comes: name its tmp as the prompt does
        tmp = tmp_path / "runs" / run_id(tmp_path) / "tmp"
        commands = [f"printf 'print(1)' > {tmp}/dbg.py && python3 {tmp}/dbg.py", f"ls {tmp}/../state.json"]
        for s, command in zip(steps, commands, strict=True):  # a script in its tmp; then the state beside it, a search
            s["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = json.dumps({"command": command})

    before[0] = own_tmp
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [e["step"] for e in events(tmp_path) if e["kind"] == "check_search"] == [2], r.stdout


def test_a_file_made_and_deleted_is_no_change(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [
        step("write_file", path="hello.txt", content="hi\n"),
        step("write_file", path="dbg.py", content="x = 1\n"),  # a debug script...
        step("bash", command="rm dbg.py"),  # ...deleted before finish
        FINISH,
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "outside the spec" not in r.stdout, r.stdout
    (note,) = [e for e in events(tmp_path) if e["kind"] == "notes"]
    assert (note["outside"], note["diff_lines"]) == ([], 1)
