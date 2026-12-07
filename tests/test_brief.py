"""`hank brief "question"` (issue #18): the model reads the project for the foreman and answers with a map, the files
and functions involved with their line numbers. It only reads. Each `path:line` the map cites is checked against the
project before the map is accepted, so the foreman opens only lines that exist."""

import os
import subprocess

from conftest import call, hank, reply, run_id
from test_mcp import mcp, rpc, start, tool  # noqa: F401 (mcp is a fixture)

from handyhank.tools import check_map

APP = (
    "import json\n\n\ndef load(path):\n    with open(path) as f:\n        return json.load(f)\n"
    + "".join(f"# filler {i}\n" for i in range(8))
    + "\n\ndef save(path, data):\n    with open(path, 'w') as f:\n        json.dump(data, f)\n"
)  # load at line 4, save at line 17, 19 lines in all
QUESTION = "Where is the data file read and written?"
MAP = "- app.py:4-6 `load`: reads the JSON file\n- app.py:17-19 `save`: writes it back"


def project(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "app"]):
        subprocess.run(["git", "-C", str(repo), *argv], check=True)
    return repo


def step(name, **args):
    return reply([call(name, **args)])


def brief(tmp_path, url, repo):
    return hank(tmp_path, url, "brief", QUESTION, "--repo", str(repo))


def results(request):
    """The tool results a request sent to the model, in order."""
    return [m["content"] for m in request["messages"] if m["role"] == "tool"]


def test_a_brief_reads_answers_with_the_map_and_changes_nothing(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [
        step("read_file", path="app.py"),
        step("write_file", path="notes.txt", content="x\n"),  # not a brief's tool: refused, nothing written
        step("answer", map=MAP),
    ]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert MAP in r.stdout
    assert any(QUESTION in str(m["content"]) for m in seen[0]["messages"])
    names = {t["function"]["name"] for t in seen[0]["tools"]}
    assert {"read_file", "grep", "answer"} <= names
    assert not names & {"write_file", "edit_file", "bash", "finish"}, names
    assert not (repo / "notes.txt").exists()
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
    assert status.stdout == ""
    assert MAP in hank(tmp_path, url, "report", run_id(tmp_path)).stdout  # a paused brief, resumed, shows it too


def test_a_citation_that_does_not_exist_is_refused(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    bad = "- app.py:99 `load`: reads it\n- nope.py:3 `save`: writes it"
    script += [step("answer", map=bad), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    refusal = results(seen[1])[-1]
    assert "app.py:99" in refusal and "nope.py:3" in refusal, refusal
    assert MAP in r.stdout and bad not in r.stdout


def test_a_name_at_the_wrong_line_is_refused_with_where_it_is(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [step("answer", map="- app.py:17 `load`: reads the JSON file"), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    refusal = results(seen[1])[-1]
    assert "app.py:17" in refusal and "app.py:4" in refusal, refusal


def test_a_map_that_cites_no_line_is_refused(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [step("answer", map="It is all in the app module."), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 2  # the first answer was refused, so the model was asked again
    assert MAP in r.stdout and "It is all in the app module." not in r.stdout


def test_a_brief_reads_past_the_exploring_limit(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [step("read_file", path="app.py", offset=i, limit=1) for i in range(1, 15)]  # small profile: 12
    script += [step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    for text in results(seen[-1]):
        assert "BLOCKED" not in text and "without a change" not in text, text


def reads(n):
    """n read steps, each different, so that no loop is detected (the small profile has 50 steps)."""
    return [step("read_file", path="app.py", offset=i % 19 + 1, limit=i // 19 + 1) for i in range(n)]


def test_a_brief_out_of_steps_answers_with_what_it_read(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [*reads(50), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert MAP in r.stdout
    last = seen[-1]
    assert [t["function"]["name"] for t in last["tools"]] == ["answer"]
    assert "Your steps are used" in last["messages"][-1]["content"]


def test_a_brief_that_does_not_answer_at_the_end_pauses(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [*reads(50), reply(content="I need to read more."), reply(content="Still reading.")]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 3, r.stdout + r.stderr
    assert "Out of steps" in r.stdout
    assert len(seen) == 52  # two last requests, then the pause


WRONG = "- app.py:4-6 `load`: reads the JSON file\n- app.py:9 `save`: writes it back"  # save is at line 17


def test_a_last_map_that_is_refused_gets_one_more_request(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [*reads(50), step("answer", map=WRONG), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert MAP in r.stdout and "NOTE" not in r.stdout
    assert "it is at app.py:17" in results(seen[-1])[-1]  # the refusal says where the name is
    assert "Last request" in seen[-1]["messages"][-1]["content"]
    assert [t["function"]["name"] for t in seen[-1]["tools"]] == ["answer"]


def test_a_last_map_still_wrong_goes_to_the_foreman_flagged(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [*reads(50), step("answer", map=WRONG), step("answer", map=WRONG)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "NOTE: this map was not fixed before the brief ran out of requests: 1 of its 2 citations" in r.stdout
    assert WRONG in r.stdout
    assert "- app.py:9 `save` is not in those lines (it is at app.py:17)" in r.stdout
    assert len(seen) == 52


def test_the_mcp_server_offers_a_brief(tmp_path, fake, mcp):  # noqa: F811 (the fixture)
    script = fake[0]
    repo = project(tmp_path)
    script += [step("answer", map=MAP)]
    start(mcp)
    found = {t["name"]: t for t in rpc(mcp, "tools/list", id=7)["result"]["tools"]}
    assert found["hank_brief"]["inputSchema"]["required"] == ["question"]
    text, error = tool(mcp, "hank_brief", question=QUESTION, repo=str(repo))
    assert not error, text
    rid = next(d for d in os.listdir(tmp_path / "runs") if not d.startswith("."))
    assert rid in text  # the id comes back at once; the brief goes on in the background
    text, error = tool(mcp, "hank_wait", id=rid, seconds=30)
    assert not error and "status: done" in text, text
    text, error = tool(mcp, "hank_report", id=rid)
    assert not error and MAP in text, text


def test_a_call_site_is_a_good_citation(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    (repo / "main.py").write_text("from app import load\n\n\ndef main():\n    return load('x')\n")  # load at line 5
    first = "- main.py:5 `load`: main reads the data\n- app.py:4 `load`: reads the file"
    script += [step("answer", map=first), step("answer", map=MAP)]  # the second only if the first is refused
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == 1  # accepted at once: the name is in the cited lines, where it is called


def test_a_name_that_is_not_in_the_file_is_refused(tmp_path, fake):
    script, seen, _, url = fake
    repo = project(tmp_path)
    script += [step("answer", map="- app.py:4 `parse`: parses the file"), step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    refusal = results(seen[1])[-1]
    assert "app.py:4" in refusal and "parse" in refusal and "Error" not in refusal, refusal


def test_an_ordinary_run_offers_no_answer(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [step("write_file", path="hello.txt", content="hi\n"), step("finish", summary="done")]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "answer" not in {t["function"]["name"] for t in seen[0]["tools"]}  # it would close without the checks


def test_a_name_belongs_to_the_citation_it_follows(tmp_path):
    repo = project(tmp_path)
    (repo / "main.py").write_text("from app import load\n\n\ndef main():\n    return load('x')\n")
    assert check_map("- app.py:17-19 writes it; main.py:5 `load` reads it", str(repo)) == ""
    refusal = check_map("- app.py:17 `load` reads it", str(repo))
    assert "app.py:17 `load`" in refusal and "app.py:4" in refusal, refusal


def test_a_briefs_report_lists_no_changed_files(tmp_path, fake):
    script, _, _, url = fake
    repo = project(tmp_path)
    (repo / "app.py").write_text(APP + "# the foreman's own edit, not yet committed\n")
    script += [step("answer", map=MAP)]
    r = brief(tmp_path, url, repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "## Changed files" not in r.stdout and "app.py |" not in r.stdout, r.stdout
