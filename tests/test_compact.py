"""compact() must shrink in one pass and then leave history untouched, so the server's prompt cache stays valid."""

import copy

from handyhank.agent import compact


def conversation(n, size=5000):
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i in range(n):
        msgs.append({"role": "assistant", "content": f"step {i}"})
        msgs.append({"role": "tool", "content": "x" * size})
    return msgs


def total(msgs):
    return sum(len(m["content"]) for m in msgs)


def test_under_limit_is_untouched():
    msgs = conversation(5)
    before = copy.deepcopy(msgs)
    compact(msgs, limit=100_000)
    assert msgs == before


def test_over_limit_shrinks_to_target_and_then_stays_stable():
    msgs = conversation(40)  # ~200k characters
    compact(msgs, limit=150_000)
    assert total(msgs) < 150_000 * 0.65  # one pass down to ~60%, well below the limit
    assert msgs[-1]["content"] == "x" * 5000  # recent results are kept whole
    snapshot = copy.deepcopy(msgs)
    msgs += conversation(2)[2:]  # a couple more steps, still under the limit
    compact(msgs, limit=150_000)
    assert msgs[: len(snapshot)] == snapshot  # old messages unchanged: the prompt cache prefix survives
