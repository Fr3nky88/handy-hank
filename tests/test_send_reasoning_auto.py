"""send_reasoning: auto, the default. The first time a run would send the model's reasoning back (a reply that carries
reasoning_content, then its tool results), Hank measures once whether the chat template renders it, as `hank doctor`
does: the same short history twice, max_tokens 1, without and then with a long reasoning. It sends the reasoning back
from then on only when the prompt grew by 100 tokens or more. A failed measure means off and the run goes on; true and
false skip the measure; any other value is refused before the run starts."""

import pytest
from conftest import call, events, hank, reply
from test_doctor_probe import prompt

THOUGHT = "I will write hello.txt, then finish."
WRITE = call("write_file", path="hello.txt", content="hi\n")
FINISH = call("finish", summary="ok")


def reasoned(*calls, field="reasoning_content"):
    """A reply with its reasoning apart, as llama.cpp's server sends it (OpenRouter: field reasoning)."""
    answer = reply(list(calls))
    answer["choices"][0]["message"][field] = THOUGHT
    return answer


def measures(seen):
    return [s for s in seen if s.get("max_tokens") == 1]


def resent(body, field="reasoning_content"):
    """The assistant turns of a request that carry the model's own reasoning in field."""
    return [m for m in body["messages"] if m.get(field) == THOUGHT]


def measured(tmp_path):
    return [{k: e[k] for k in ("value", "growth")} for e in events(tmp_path) if e["kind"] == "send_reasoning"]


def test_auto_measures_once_and_sends_back_what_the_template_renders(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reasoned(WRITE), prompt(120), prompt(590), reasoned(WRITE), reasoned(FINISH)]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not resent(seen[0]) and len(measures(seen)) == 2, "one measure: two requests, before the first resend"
    without, with_ = seen[1], seen[2]  # the same short history: without the reasoning, then with it
    turn = next(m for m in with_["messages"] if m["role"] == "assistant")
    assert turn.get("tool_calls") and len(turn["reasoning_content"]) >= 1500, turn
    plain = {k: v for k, v in turn.items() if k != "reasoning_content"}
    assert without["messages"] == [plain if m is turn else m for m in with_["messages"]]
    assert without["model"] == "fake" and with_["max_tokens"] == 1
    assert len(resent(seen[3])) == 1 and len(resent(seen[4])) == 2, "the chain's reasoning goes back"
    assert measured(tmp_path) == [{"value": True, "growth": 470}]


def test_the_reasoning_goes_back_under_the_key_it_came_in(tmp_path, fake, spec):
    """OpenRouter, vLLM, Ollama's /v1 and Groq return the reasoning in `reasoning`; Ollama's /v1 reads only
    `reasoning` back (its Message struct has no reasoning_content) and Groq documents only `reasoning` on input. So
    Hank sends it back, and measures it, in the field it came in: reasoning_content only where it came as such."""
    script, seen, _, url = fake
    routed = [reasoned(c, field="reasoning") for c in (WRITE, WRITE, FINISH)]
    script += [routed[0], prompt(120), prompt(590), routed[1], routed[2]]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    turn = next(m for m in seen[2]["messages"] if m["role"] == "assistant")
    assert len(turn["reasoning"]) >= 1500, "the measure uses the field the server returned"
    assert len(resent(seen[3], "reasoning")) == 1 and len(resent(seen[4], "reasoning")) == 2, seen[4]
    assert not [m for s in seen for m in s["messages"] if "reasoning_content" in m], "never renamed"
    assert measured(tmp_path) == [{"value": True, "growth": 470}]


def test_auto_keeps_the_reasoning_when_the_template_drops_it(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reasoned(WRITE), prompt(120), prompt(122), reasoned(FINISH)]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(measures(seen)) == 2 and not resent(seen[3]), seen[3]
    assert measured(tmp_path) == [{"value": False, "growth": 2}]


def test_a_failed_measure_means_off_and_the_run_goes_on(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reasoned(WRITE), 500, reasoned(FINISH)]  # the first request of the measure gets an HTTP error
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(measures(seen)) == 1 and not resent(seen[2]), seen[2]
    assert measured(tmp_path) == [{"value": False, "growth": None}]


def test_no_reasoning_no_measure(tmp_path, fake, spec):
    script, seen, _, url = fake
    script += [reply([WRITE]), reply([FINISH])]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not measures(seen) and not measured(tmp_path)


@pytest.mark.parametrize("send", [True, False])
def test_true_and_false_skip_the_measure(tmp_path, fake, spec, send):
    script, seen, _, url = fake
    script += [reasoned(WRITE), reasoned(FINISH)]
    config = {"url": url, "model": "fake", "sandbox": False, "send_reasoning": send}
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not measures(seen) and not measured(tmp_path)
    assert bool(resent(seen[1])) is send


def test_another_value_is_refused(tmp_path, fake, spec):
    _, seen, _, url = fake
    config = {"url": url, "model": "fake", "sandbox": False, "send_reasoning": "yes"}
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 1 and not seen, r.stdout + r.stderr
    assert "send_reasoning" in r.stderr and "true, false or auto" in r.stderr, r.stderr
