"""Tools by task type: the core tools always, a tool with topics only for a task with one of them or that names it in
`tools:`. Also: a resumed run and a budget extension are saved at once, so `hank status` and `hank watch` see them."""

import json
from pathlib import Path

import pytest
import yaml
from conftest import call, hank, reply, run_id

from handyhank import prompts
from handyhank.toolkit import tool, tools_of

CORE = {"bash", "read_file", "write_file", "edit_file", "grep", "update_plan", "run_checks", "ask_foreman", "finish"}
WEB = {"web_search", "web_fetch"}
SERVERS = {"browser", "bash_background", "bash_output", "kill_process"}
WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
FINISH = reply([call("finish", summary="done")])


def update(spec, **extra):
    path = Path(spec)
    path.write_text(yaml.safe_dump({**yaml.safe_load(path.read_text()), **extra}))


def offered(request):
    return {t["function"]["name"] for t in request["tools"]}


def state(tmp_path):
    return json.loads((tmp_path / "runs" / run_id(tmp_path) / "state.json").read_text())


def test_a_tool_with_topics_goes_only_to_tasks_with_one_of_them_or_that_name_it():
    from handyhank.toolkit import pick

    class Kit:
        @tool
        def core(self) -> str:
            """Always sent."""

        @tool(topics={"web", "server"})
        def serve(self) -> str:
            """Only for web or server tasks."""

    tools = tools_of(Kit())
    assert list(tools) == ["core", "serve"]
    assert list(pick(tools, ["docs", "profile-small"])) == ["core"]
    assert list(pick(tools, ["server"])) == ["core", "serve"]
    assert list(pick(tools, [], ["serve"])) == ["core", "serve"]
    with pytest.raises(ValueError, match="teleport"):
        pick(tools, ["web"], ["serve", "teleport"])


@pytest.mark.parametrize(
    "extra, tools",
    [
        ({}, CORE),
        ({"topics": ["research"]}, CORE | WEB),
        ({"topics": ["web"]}, CORE | SERVERS),
        ({"topics": ["server", "data"]}, CORE | SERVERS),
        ({"tools": ["browser"]}, CORE | {"browser"}),
    ],
)
def test_a_run_sends_the_core_tools_and_those_of_its_topics(tmp_path, fake, spec, extra, tools):
    script, seen, _, url = fake
    update(spec, **extra)
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert offered(seen[0]) == tools


def test_a_package_json_makes_a_web_project(tmp_path, fake, spec):
    script, seen, _, url = fake
    (tmp_path / "repo" / "package.json").write_text("{}\n")
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert offered(seen[0]) == CORE | SERVERS
    assert offered(seen[1]) == CORE | SERVERS  # the same list on every request


def test_the_prompt_names_no_tool_a_plain_task_lacks(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "USER_LESSONS_DIR", tmp_path / "lessons")
    text = prompts.system_prompt({"topics": []}, "/w", "/r")
    assert not [name for name in WEB | SERVERS if name in text]


def test_an_unknown_tool_is_an_error_at_start(tmp_path, fake, spec):
    _, seen, _, url = fake
    update(spec, tools=["browser", "teleport"])
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode != 0 and not seen
    assert "teleport" in r.stderr and "unknown tool" in r.stderr
    assert not (tmp_path / "runs").exists() or not list((tmp_path / "runs").iterdir())  # no run left behind


def test_a_resumed_run_is_marked_running_at_once(tmp_path, fake, spec):
    script, _, before, url = fake
    script += [reply([call("ask_foreman", question="Which text?")])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 3, r.stdout + r.stderr
    seen_status = []
    before[1] = lambda: seen_status.append(state(tmp_path)["status"])  # while the first resumed turn runs
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "resume", run_id(tmp_path), "hi")
    assert r.returncode == 0, r.stdout + r.stderr
    assert seen_status == ["running"], "state.json still said needs_input: hank watch would exit at once"


def test_a_budget_extension_is_saved_at_once(tmp_path, fake, spec):
    script, _, before, url = fake
    (tmp_path / "repo" / "errors.txt").write_text("error a\nerror b\n")
    update(spec, max_steps=2, checks=[{"name": "errors", "cmd": "cat errors.txt; test ! -s errors.txt"}])
    fix = reply([call("write_file", path="errors.txt", content="error a\n")])
    look = reply([call("grep", pattern="error")])
    script += [fix, look, reply([call("write_file", path="errors.txt", content="")]), FINISH]
    segments = []
    before[2] = lambda: segments.append((state(tmp_path)["segment"], state(tmp_path)["step"]))
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert segments == [(2, 2)], "hank status showed the old segment until the next turn ended"
