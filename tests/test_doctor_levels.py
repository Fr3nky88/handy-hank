"""`hank doctor`, the effort check reads the reasoning levels from the chat template: llama.cpp's server reports its
template in /props, and a template such as Qwen4's checks reasoning_effort against the levels it takes (xhigh, high,
low, off) and names a default. The check then reports those levels, the default and the level the config's
extra_body sets, and sends no request; without such a template it tries the request fields as before."""

from conftest import PAGES
from test_doctor import doctor, ping
from test_doctor_probe import KNOBS, knob_requests, thinking

QWEN4 = """{%- set reasoning_effort = reasoning_effort | default(none) -%}
{%- if reasoning_effort is not none and reasoning_effort not in ('xhigh', 'high', 'low', 'off') -%}
    {{- raise_exception('Unexpected reasoning effort ' ~ reasoning_effort ~ '.') -}}
{%- endif -%}
{%- if enable_thinking is none -%}
    {%- set effort = reasoning_effort if reasoning_effort is not none else 'high' -%}
{%- endif -%}
{{- '<|im_start|>system\\n' + 'Reasoning effort is set to ' + effort + '.' -}}"""
LEVELS = ["xhigh", "high", "low", "off"]
CONFIG = "config.yml"  # the end of the user config's path, as HANDYHANK_CONFIG names it in the tests


def props(template):
    PAGES["/props"] = {"default_generation_settings": {"n_ctx": 65536}, "chat_template": template}


def test_the_levels_and_the_default_from_the_template(tmp_path, fake):
    script, seen, _, url = fake
    props(QWEN4)
    script.append(thinking(200))
    r, c = doctor(tmp_path, url, "effort")
    effort = c["effort"]
    assert r.returncode == 0, r.stdout + r.stderr
    assert effort["status"] == "ok", effort
    assert effort["detail"] == "the chat template takes reasoning_effort xhigh, high, low, off (default high)", effort
    assert effort["value"] == {"levels": LEVELS, "default": "high", "set": None}, effort
    fix = effort["fix"]
    assert fix.startswith("to choose how much the model thinks, add this to its extra_body in "), fix
    assert CONFIG in fix, fix
    assert fix.endswith(': {"chat_template_kwargs": {"reasoning_effort": "<level>"}}, with one of those levels'), fix
    assert not knob_requests(seen), "the levels are known: no request field is tried"
    assert not [s for s in seen if s.get("max_tokens") == 100], "nothing is sent at half the probe's tokens"


def test_the_level_the_extra_body_sets(tmp_path, fake):
    script, seen, _, url = fake
    props(QWEN4)
    for extra, level in [
        ({"chat_template_kwargs": {"reasoning_effort": "xhigh"}}, "xhigh"),  # into the template
        ({"reasoning_effort": "low"}, "low"),  # top level: llama.cpp's server passes it to the template too
    ]:
        script.append(thinking(200))
        config = {"url": url, "model": "fake", "sandbox": False, "extra_body": extra}
        effort = doctor(tmp_path, url, "effort", config=config)[1]["effort"]
        assert effort["status"] == "ok" and effort["fix"] is None, effort
        assert effort["detail"] == (
            f"the chat template takes reasoning_effort xhigh, high, low, off (default high); extra_body sets {level}"
        ), effort
        assert effort["value"] == {"levels": LEVELS, "default": "high", "set": level}, effort
    assert not [s for s in seen if s.get("max_tokens") == 100], "no request field is tried at half the probe's tokens"


def test_the_levels_even_when_the_probe_saw_no_reasoning(tmp_path, fake):
    script, seen, _, url = fake
    props(QWEN4)
    script.append(ping())  # no reasoning in the reply: the levels come from the template all the same
    effort = doctor(tmp_path, url, "effort")[1]["effort"]
    assert effort["status"] == "ok" and effort["value"]["levels"] == LEVELS, effort


def test_levels_without_a_default(tmp_path, fake):
    script, seen, _, url = fake
    props('{%- if reasoning_effort not in ["low", "medium", "high"] -%}{{- raise_exception("no") -}}{%- endif -%}')
    script.append(thinking(200))
    effort = doctor(tmp_path, url, "effort")[1]["effort"]
    assert effort["detail"] == "the chat template takes reasoning_effort low, medium, high", effort
    assert effort["value"] == {"levels": ["low", "medium", "high"], "default": None, "set": None}, effort
    assert not knob_requests(seen)


def test_a_template_without_levels_falls_back_to_the_fields(tmp_path, fake):
    script, seen, _, url = fake
    for page in ("{{- messages -}}", None):  # a template that names no levels, then a /props without a template
        PAGES.clear()
        if page is not None:
            props(page)
        else:
            PAGES["/props"] = {"default_generation_settings": {"n_ctx": 65536}}
        script += [thinking(200), ping()]
        effort = doctor(tmp_path, url, "effort")[1]["effort"]
        assert effort["status"] == "ok" and effort["value"] == KNOBS[0], effort  # the first field halves it
    assert len(knob_requests(seen)) == 2


def test_no_reply_is_still_unknown(tmp_path, fake):
    script, _, _, url = fake
    props(QWEN4)
    script.append(500)
    effort = doctor(tmp_path, url, "effort")[1]["effort"]
    assert effort["status"] == "unknown" and effort["detail"] == "no reply from the model", effort
