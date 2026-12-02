"""Declare tools as plain annotated methods: the JSON schema sent to the model is generated from the signature."""

import inspect
import types
from typing import Annotated, Union, get_args, get_origin, get_type_hints

JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


class Pause(Exception):
    """Raised by a tool to pause the run until the foreman answers (kind: 'question' or 'search')."""

    def __init__(self, question: str, kind: str = "question"):
        super().__init__(question)
        self.question, self.kind = question, kind


class Finished(Exception):
    """Raised by the finish tool once the acceptance checks pass."""

    def __init__(self, summary: str, checks: str):
        super().__init__(summary)
        self.summary, self.checks = summary, checks


def tool(fn):
    """Mark a method as a tool for the local model. Parameters must be Annotated[type, "description"]."""
    fn.is_tool = True
    return fn


def _json_type(typ) -> dict:
    origin = get_origin(typ)
    if origin in (Union, types.UnionType):  # Optional[X] / X | None -> X
        return _json_type(next(a for a in get_args(typ) if a is not type(None)))
    if origin is list:
        item = (get_args(typ) or (str,))[0]
        return {"type": "array", "items": _json_type(item)}
    return {"type": JSON_TYPES.get(origin or typ, "object")}


def schema(fn) -> dict:
    """OpenAI-style function schema for a @tool method."""
    hints = get_type_hints(fn, include_extras=True)
    props, required = {}, []
    for name, param in inspect.signature(fn).parameters.items():
        if name == "self":
            continue
        typ, desc = hints[name], ""
        if get_origin(typ) is Annotated:
            typ, desc = get_args(typ)[0], get_args(typ)[1]
        props[name] = {**_json_type(typ), "description": desc}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    parameters = {"type": "object", "properties": props, "required": required}
    return {
        "type": "function",
        "function": {"name": fn.__name__, "description": inspect.getdoc(fn), "parameters": parameters},
    }


def tools_of(*objects) -> dict:
    """All @tool methods of the given objects, by name (bound, ready to call with keyword arguments)."""
    return {name: m for obj in objects for name, m in inspect.getmembers(obj, callable) if getattr(m, "is_tool", False)}
