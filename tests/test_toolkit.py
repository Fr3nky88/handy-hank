from typing import Annotated

from handyhank.toolkit import schema, tool, tools_of


class Box:
    @tool
    def act(
        self, path: Annotated[str, "where"], items: Annotated[list[dict], "what"], n: Annotated[int, "how many"] = 1
    ):
        """Do something."""

    def helper(self):
        pass


def test_schema_from_signature():
    fn = schema(Box.act)["function"]
    assert fn["name"] == "act" and fn["description"] == "Do something."
    props = fn["parameters"]["properties"]
    assert props["path"] == {"type": "string", "description": "where"}
    assert props["items"] == {"type": "array", "items": {"type": "object"}, "description": "what"}
    assert props["n"]["type"] == "integer"
    assert fn["parameters"]["required"] == ["path", "items"]


def test_tools_of_only_marked_methods():
    assert list(tools_of(Box())) == ["act"]


def test_task_env_does_not_leak_hanks_python_settings(monkeypatch):
    from handyhank.tools import task_env

    monkeypatch.setenv("PYTHONPATH", "/somewhere/hank/src")
    env = task_env({"PYTHONPATH": "set-by-the-spec"})
    assert env["PYTHONPATH"] == "set-by-the-spec"  # the spec's env may still set it
    assert "PYTHONPATH" not in task_env() and env["CI"] == "true"


def test_the_sandbox_makes_git_read_only(tmp_path, monkeypatch):
    from handyhank import config, sandbox

    monkeypatch.setitem(config.CFG, "sandbox", True)
    monkeypatch.setattr(sandbox.sys, "platform", "linux")  # bubblewrap's argv (macOS: tests/test_sandbox.py)
    (tmp_path / ".git").mkdir()
    argv = sandbox.build_argv("true", str(tmp_path), str(tmp_path / "tmp"))
    git = str(tmp_path / ".git")
    assert ["--ro-bind", git, git] == argv[argv.index(git) - 1 : argv.index(git) + 2]
