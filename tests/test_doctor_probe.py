"""`hank doctor`, the rest of the model probe (issue #2): tokens per second, which request field makes the model think
less, whether the chat template renders the reasoning sent back, vision, the context and quantization the server
reports (LM Studio, llama.cpp, Ollama, vLLM), and every configured model with --all. Each check has a value in --json
and a fix when there is a problem; the doctor suggests and never edits the config, and reports as unknown what it
cannot learn. The fake server answers the chat requests in order from `script`."""

import base64
import json

from conftest import PAGES, POSTED, STREAMED, STREAMS, hank, reply
from test_doctor import DEAD, doctor, ping

KNOBS = [  # the request fields that may make a model think less, in the order the doctor tries them
    {"reasoning_effort": "none"},
    {"chat_template_kwargs": {"enable_thinking": False}},
    {"think": False},
    {"reasoning": {"effort": "none"}},
]
KNOB_KEYS = {key for knob in KNOBS for key in knob}
REASONED = "The user wants the ping tool called with the word hello."


def thinking(completion=200, usage=True):
    """A probe reply that reasons apart from the answer and calls the tool, in `completion` tokens."""
    answer = ping(reasoning_content=REASONED)
    answer["usage"]["completion_tokens"] = completion
    if not usage:
        del answer["usage"]
    return answer


def knob_requests(seen):
    return [s for s in seen if KNOB_KEYS & set(s)]


def reasoned(field="reasoning_content"):
    """A probe reply with reasoning and no usage: the effort check then sends no request."""
    answer = ping(**{field: REASONED})
    del answer["usage"]
    return answer


def prompt(tokens):
    """The answer to a request of max_tokens 1, with its prompt tokens (None: no usage)."""
    answer = reply(content="O", finish="length")
    answer["usage"] = {"prompt_tokens": tokens, "completion_tokens": 1}
    if tokens is None:
        del answer["usage"]
    return answer


def red():
    return reply(content="Red", finish="stop")


def lines(r):
    return [json.loads(line) for line in r.stdout.splitlines() if line.strip()]


def chunk(**delta):
    return {"choices": [{"index": 0, "delta": delta}]}


def streamed(tokens, usage=None, first=0.3, gap=0.02):
    """A streamed answer: a chunk without a token at once, the first token (reasoning) after `first` seconds, then
    one token every `gap` seconds; with `usage`, a last chunk reports that many completion tokens."""
    parts = [chunk(role="assistant"), first, chunk(reasoning_content="The")]
    for _ in range(tokens - 1):
        parts += [gap, chunk(content="x")]
    if usage:
        parts.append({"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": usage}})
    return parts


def test_speed_streamed_after_the_first_token(tmp_path, fake):
    script, seen, _, url = fake
    script.append(ping())
    STREAMS.append(streamed(20, usage=400))
    speed = doctor(tmp_path, url, "speed")[1]["speed"]
    value = speed["value"]
    assert speed["status"] == "ok" and isinstance(value, dict), speed
    assert set(value) == {"tokens_per_s", "first_token_s"}, speed
    assert 0.3 <= value["first_token_s"] < 5, speed  # the first token came 0.3 s after the request
    # 400 tokens (from usage) in 0.38 s or more after the first; 20 chunks counted would give at most 53. No lower
    # bound from the clock: a busy CI machine sleeps longer (macOS took 2 s for the 0.38 s of gaps)
    assert 53 < value["tokens_per_s"] <= 1060, speed
    detail = f"{value['tokens_per_s']} tokens/s, first token in {value['first_token_s']}s (400 tokens streamed)"
    assert speed["detail"] == detail, speed
    (body,) = STREAMED  # one streamed request: the probe's, with stream on and usage asked for
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}, body
    assert body["messages"] == seen[0]["messages"] and body["tools"] == seen[0]["tools"], body


def test_speed_counts_the_chunks_without_usage(tmp_path, fake):
    script, _, _, url = fake
    script.append(ping())
    STREAMS.append(streamed(20))
    speed = doctor(tmp_path, url, "speed")[1]["speed"]
    value = speed["value"]
    assert speed["status"] == "ok" and 0 < value["tokens_per_s"] <= 53, speed  # 20 chunks in 0.38 s or more
    detail = f"{value['tokens_per_s']} tokens/s, first token in {value['first_token_s']}s (20 tokens streamed)"
    assert speed["detail"] == detail, speed


def test_speed_unknown_when_the_server_does_not_stream(tmp_path, fake):
    script, _, _, url = fake
    for answer in [None, 500, [chunk(role="assistant")]]:  # a plain answer, an error, a stream without a token
        script.append(ping())
        if answer is not None:
            STREAMS.append(answer)
        speed = doctor(tmp_path, url, "speed")[1]["speed"]
        assert speed["status"] == "unknown" and speed["value"] is None, speed
        assert speed["detail"] == "the server does not stream", speed
    assert len(STREAMED) == 3, STREAMED
    script.append(500)  # the probe failed: no streamed request
    speed = doctor(tmp_path, url, "speed")[1]["speed"]
    assert speed["status"] == "unknown" and speed["detail"] == "no reply from the model", speed
    assert len(STREAMED) == 3, "a streamed request was sent after the probe failed"


def test_effort_the_first_field_that_halves_the_reasoning(tmp_path, fake):
    script, seen, _, url = fake
    script += [thinking(200), reply(content="Let me think about", finish="length"), ping()]
    config = {"url": url, "model": "fake", "sandbox": False, "extra_body": {"top_k": 20}}
    r, c = doctor(tmp_path, url, "effort", config=config)
    effort = c["effort"]
    assert r.returncode == 0, r.stdout + r.stderr
    assert effort["status"] == "ok" and effort["value"] == KNOBS[1], effort
    assert "extra_body" in effort["fix"] and json.dumps(KNOBS[1]) in effort["fix"], effort
    first, second = knob_requests(seen)  # one field at a time; the first that works is kept, the rest not tried
    assert first["reasoning_effort"] == "none" and second["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_effort" not in second
    for s in (first, second):  # the probe's request with the field, capped at half the probe's 200 tokens
        assert s["messages"] == seen[0]["messages"] and s["tools"] == seen[0]["tools"]
        assert s["max_tokens"] == 100 and s["top_k"] == 20


def test_effort_no_field_halves_it(tmp_path, fake):
    script, seen, _, url = fake
    no_tool, cut = reply(content="Hello!", finish="stop"), reply(content="Hmm, the user", finish="length")
    script += [thinking(200), no_tool, cut, 500, "close"]
    r, c = doctor(tmp_path, url, "effort")
    effort = c["effort"]
    assert r.returncode == 0 and effort["status"] == "ok" and effort["value"] is None, r.stdout + r.stderr
    assert "MODEL-SERVER.md" in effort["fix"], effort
    assert effort["detail"].endswith("(tried reasoning_effort, chat_template_kwargs, think, reasoning)"), effort
    tried = knob_requests(seen)  # no tool call, cut at the cap, an HTTP error, no answer: none works
    assert len(tried) == 4 and [{k: s[k] for k in knob} for s, knob in zip(tried, KNOBS, strict=True)] == KNOBS


def test_effort_unknown_without_reasoning_usage_or_a_whole_reply(tmp_path, fake):
    script, seen, _, url = fake
    cut = thinking(200)
    cut["choices"][0]["finish_reason"] = "length"
    for answer, words in [(ping(), "no reasoning"), (thinking(usage=False), "usage"), (cut, "max_tokens")]:
        script.append(answer)
        effort = doctor(tmp_path, url, "effort")[1]["effort"]
        assert effort["status"] == "unknown" and effort["value"] is None and words in effort["detail"], effort
    assert not knob_requests(seen)  # nothing to measure against: no request is sent
    effort = doctor(tmp_path, DEAD, "effort")[1]["effort"]
    assert effort["status"] == "unknown" and effort["detail"] == "no reply from the model", effort


def test_resend_reasoning_the_template_renders(tmp_path, fake):
    script, seen, _, url = fake
    script += [reasoned(), prompt(120), prompt(590)]
    c = doctor(tmp_path, url, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "ok" and c["value"] is True and c["fix"] is None, c  # auto, the default, sends it back
    assert (
        c["detail"]
        == "the chat template renders the reasoning of earlier turns (+470 prompt tokens); auto sends it back"
    )
    without, with_ = seen[1], seen[2]  # the same short history twice: without, then with the reasoning
    assert without["model"] == "fake" and without["max_tokens"] == with_["max_tokens"] == 1
    turn = next(m for m in with_["messages"] if m["role"] == "assistant")
    assert turn.get("tool_calls") and len(turn["reasoning_content"]) >= 1500
    plain = {k: v for k, v in turn.items() if k != "reasoning_content"}
    assert without["messages"] == [plain if m is turn else m for m in with_["messages"]]
    for send, status in [(True, "ok"), (False, "warn")]:
        script += [reasoned(), prompt(120), prompt(590)]
        config = {"url": url, "model": "fake", "sandbox": False, "send_reasoning": send}
        c = doctor(tmp_path, url, "send_reasoning", config=config)[1]["send_reasoning"]
        assert c["status"] == status and c["value"] is True, c
        assert c["detail"] == "the chat template renders the reasoning of earlier turns (+470 prompt tokens)", c
    assert "set send_reasoning: auto" in c["fix"] and "auto is the default" in c["fix"], c


def test_resend_reasoning_the_template_drops(tmp_path, fake):
    script, _, _, url = fake
    script += [reasoned(), prompt(120), prompt(122)]
    c = doctor(tmp_path, url, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "ok" and c["value"] is False and c["fix"] is None, c
    assert (
        c["detail"]
        == "the chat template drops the reasoning of earlier turns (+2 prompt tokens); auto does not send it"
    )
    for send, status in [(False, "ok"), (True, "warn")]:
        script += [reasoned(), prompt(120), prompt(122)]
        config = {"url": url, "model": "fake", "sandbox": False, "send_reasoning": send}
        c = doctor(tmp_path, url, "send_reasoning", config=config)[1]["send_reasoning"]
        assert c["status"] == status and c["value"] is False, c
        assert c["detail"] == "the chat template drops the reasoning of earlier turns (+2 prompt tokens)", c
    assert "set send_reasoning: auto" in c["fix"] and "auto is the default" in c["fix"], c


def test_resend_reasoning_returned_in_reasoning_as_openrouter_does(tmp_path, fake):
    script, seen, _, url = fake
    script += [reasoned("reasoning"), prompt(120), prompt(590)]  # Hank sends it back in the field it came in
    c = doctor(tmp_path, url, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "ok" and c["value"] is True and "+470 prompt tokens" in c["detail"], c
    turn = next(m for m in seen[2]["messages"] if m["role"] == "assistant")
    assert len(turn["reasoning"]) >= 1500 and "reasoning_content" not in turn, turn


def test_resend_unknown_without_usage_or_reasoning(tmp_path, fake):
    script, seen, _, url = fake
    script += [reasoned(), prompt(None), prompt(None)]
    c = doctor(tmp_path, url, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "unknown" and c["value"] is None and "prompt_tokens" in c["detail"], c
    sent = len(seen)
    script.append(ping())  # no reasoning apart from the answer: nothing Hank would send back
    c = doctor(tmp_path, url, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "unknown" and c["value"] is None and "reasoning_content or reasoning" in c["detail"], c
    assert not [s for s in seen[sent:] for m in s["messages"] if m["role"] == "assistant"]  # no request for it
    c = doctor(tmp_path, DEAD, "send_reasoning")[1]["send_reasoning"]
    assert c["status"] == "unknown" and c["detail"] == "no reply from the model", c


def test_vision_an_image_accepted(tmp_path, fake):
    script, seen, _, url = fake
    script += [ping(), red()]
    r, c = doctor(tmp_path, url, "vision")
    vision = c["vision"]
    assert r.returncode == 0 and vision["status"] == "warn" and vision["value"] is True, r.stdout + r.stderr
    assert "vision: true" in vision["fix"], vision
    request = seen[1]  # one request with a small inline image, max_tokens 1, no tools
    assert request["model"] == "fake" and request["max_tokens"] == 1 and "tools" not in request
    (message,) = request["messages"]
    parts = {part["type"]: part for part in message["content"]}
    assert set(parts) == {"text", "image_url"}
    image = parts["image_url"]["image_url"]["url"]
    assert image.startswith("data:image/png;base64,")
    assert base64.b64decode(image.split(",", 1)[1]).startswith(b"\x89PNG")
    script += [ping(), red()]
    config = {"url": url, "model": "fake", "sandbox": False, "vision": True}
    vision = doctor(tmp_path, url, "vision", config=config)[1]["vision"]
    assert vision["status"] == "ok" and vision["value"] is True and vision["fix"] is None, vision


def test_vision_an_image_rejected(tmp_path, fake):
    script, _, _, url = fake
    script += [ping(), 400]
    config = {"url": url, "model": "fake", "sandbox": False, "vision": True}
    r, c = doctor(tmp_path, url, "vision", config=config)
    vision = c["vision"]
    assert r.returncode == 1 and vision["status"] == "fail" and vision["value"] is False, r.stdout + r.stderr
    assert "400" in vision["detail"] and "vision: false" in vision["fix"], vision
    script += [ping(), 400]
    r, c = doctor(tmp_path, url, "vision")
    assert r.returncode == 0 and c["vision"]["status"] == "ok" and c["vision"]["value"] is False, c["vision"]


def test_vision_unknown_without_an_answer(tmp_path, fake):
    script, _, _, url = fake
    script += [ping(), "close"]
    vision = doctor(tmp_path, url, "vision")[1]["vision"]
    assert vision["status"] == "unknown" and vision["value"] is None, vision
    vision = doctor(tmp_path, DEAD, "vision")[1]["vision"]
    assert vision["status"] == "unknown" and vision["detail"] == "no reply from the model", vision


def test_server_context_and_quantization_from_ollama(tmp_path, fake):
    script, _, _, url = fake
    PAGES["/api/show"] = {  # Ollama answers a POST with the model's name
        "parameters": 'num_ctx 65536\nstop "<|im_end|>"',
        "model_info": {"general.architecture": "qwen3", "qwen3.context_length": 262144},
        "details": {"quantization_level": "Q4_K_M"},
    }
    script.append(ping())
    c = doctor(tmp_path, url, "context", "quantization")[1]
    assert c["context"]["status"] == "ok" and c["context"]["value"] == 65536, c["context"]  # num_ctx: as loaded
    assert c["quantization"]["status"] == "ok" and c["quantization"]["value"] == "Q4_K_M", c["quantization"]
    assert POSTED["/api/show"]["model"] == "fake"
    PAGES["/api/show"] = {**PAGES["/api/show"], "parameters": 'stop "<|im_end|>"'}  # no num_ctx: the model's own
    script.append(ping())
    c = doctor(tmp_path, url, "context")[1]["context"]
    assert c["status"] == "ok" and c["value"] == 262144, c


def test_server_context_from_vllm_and_no_quantization(tmp_path, fake):
    script, _, _, url = fake
    PAGES["/v1/models"] = {"data": [{"id": "other", "max_model_len": 8192}, {"id": "fake", "max_model_len": 40960}]}
    script.append(ping())
    c = doctor(tmp_path, url, "context", "quantization")[1]
    assert c["context"]["status"] == "ok" and c["context"]["value"] == 40960, c["context"]
    q = c["quantization"]
    assert q["status"] == "unknown" and q["value"] is None and "does not report" in q["detail"], q
    q = doctor(tmp_path, DEAD, "quantization")[1]["quantization"]
    assert q["status"] == "unknown" and q["detail"] == "no reply from the model", q


def test_server_context_for_runs_too(fake):
    from handyhank import models

    PAGES["/v1/models"] = {"data": [{"id": "fake", "max_model_len": 40960}]}
    models.context_window.cache_clear()
    try:
        assert models.context_window(fake[3], "fake") == 40960
    finally:
        models.context_window.cache_clear()


def test_server_holds_less_than_the_configured_context(tmp_path, fake):
    script, _, _, url = fake
    PAGES["/props"] = {"default_generation_settings": {"n_ctx": 65536}}
    script.append(ping())
    config = {"url": url, "model": "fake", "sandbox": False, "context_tokens": 131072}
    c = doctor(tmp_path, url, "context", config=config)[1]["context"]
    assert c["status"] == "warn" and c["value"] == 131072 and "65536" in c["detail"], c
    assert "context_tokens" in c["fix"], c
    script.append(ping())
    config["context_tokens"] = 32768
    c = doctor(tmp_path, url, "context", config=config)[1]["context"]
    assert c["status"] == "ok" and c["value"] == 32768, c


def test_server_quantization_under_4_bits(tmp_path, fake):
    script, _, _, url = fake
    for name, status in [("IQ3_S", "warn"), ("Q2_K", "warn"), ("Q8_0", "ok"), ("F16", "ok")]:
        PAGES["/api/v0/models/fake"] = {"loaded_context_length": 65536, "quantization": name}  # LM Studio
        script.append(ping())
        q = doctor(tmp_path, url, "quantization")[1]["quantization"]
        assert q["status"] == status and q["value"] == name and bool(q["fix"]) == (status == "warn"), q


def two_models(url, **more):
    models = {"a": {"url": url, "model": "fake-a"}, "b": {"url": url, "model": "fake-b", "vision": True}}
    return {"sandbox": False, "default_model": "a", "models": models, **more}


def test_every_model_with_all(tmp_path, fake):
    script, seen, _, url = fake
    script += [ping(), red(), ping(), red()]  # each model: the probe, then the image
    r = hank(tmp_path, url, "doctor", "--json", "--all", config=two_models(url, judge_model="b"))
    assert r.returncode == 0, r.stdout + r.stderr
    checks = lines(r)
    owners = [c.get("model", "no model key") for c in checks]
    assert owners == sorted(owners, key=["a", "b", None].index), owners  # a's, then b's, then the machine's
    names = {m: [c["name"] for c in checks if c["model"] == m] for m in ("a", "b", None)}
    assert names["a"] == names["b"] and {"model", "tool_calls", "vision", "context"} <= set(names["a"]), names
    assert names[None].count("sandbox") == 1 and "model" not in names[None], names
    vision = {c["model"]: c["status"] for c in checks if c["name"] == "vision"}
    assert vision == {"a": "warn", "b": "ok"}  # each with its own settings: vision off for a, on for b
    assert list(dict.fromkeys(s["model"] for s in seen)) == ["fake-a", "fake-b"]
    script += [ping(), red(), ping(), red()]
    out = hank(tmp_path, url, "doctor", "--all", config=two_models(url)).stdout.splitlines()
    assert [line for line in out if line.startswith("== ")] == ["== a ==", "== b ==", "== machine =="], out


def test_every_check_names_its_model(tmp_path, fake):
    script, seen, _, url = fake
    script += [ping(), red()]
    checks = lines(hank(tmp_path, url, "doctor", "--json", config=two_models(url)))
    owners = {c.get("model", "no model key") for c in checks}
    assert owners == {"a", None} and {s["model"] for s in seen} == {"fake-a"}, owners  # the default model only
    out = hank(tmp_path, DEAD, "doctor", config=two_models(DEAD)).stdout.splitlines()
    assert not [line for line in out if line.startswith("== ")], out  # headers with --all only


def test_every_model_with_a_judge_that_is_not_configured(tmp_path):
    r = hank(tmp_path, DEAD, "doctor", "--all", config=two_models(DEAD, judge_model="nope"))
    assert r.returncode == 1 and "unknown model 'nope'" in r.stderr, r.stdout + r.stderr
    r = hank(tmp_path, DEAD, "doctor", "--all", "--model", "a", config=two_models(DEAD))
    assert r.returncode == 2 and "not allowed with" in r.stderr, r.stdout + r.stderr
