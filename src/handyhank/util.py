"""Small shared text helpers."""


def cut(s, n=12000):
    return s if len(s) <= n else s[:n] + f"\n...[truncated, {len(s) - n} characters omitted]"


def tail(s, n=40):
    return "\n".join(s.splitlines()[-n:])
