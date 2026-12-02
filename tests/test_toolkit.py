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
