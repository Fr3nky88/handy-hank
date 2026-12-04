"""Secrets: variables of Hank's environment that a task may use, masked in everything the foreman reads."""

import os

MASK = "[secret {name}]"


def values(spec):
    """{name: value} of the spec's secrets that are set in Hank's environment."""
    return {n: os.environ[n] for n in spec.get("secrets") or [] if os.environ.get(n)}


def mask(text, secrets):
    """Every occurrence of a secret's value becomes [secret NAME], longest value first; also inside lists and dicts."""
    if not secrets:
        return text
    if isinstance(text, list):
        return [mask(x, secrets) for x in text]
    if isinstance(text, dict):
        return {k: mask(v, secrets) for k, v in text.items()}
    if isinstance(text, str):
        for value, name in sorted(((v, n) for n, v in secrets.items() if v), key=lambda x: -len(x[0])):
            text = text.replace(value, MASK.format(name=name))
    return text
