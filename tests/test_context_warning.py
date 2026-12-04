"""The context size: a run says so once when it has to assume it, and says nothing when it knows it."""

from conftest import PAGES, call, events, hank, reply

FINISH = reply([call("finish", summary="ok")])
WRITE = reply([call("write_file", path="hello.txt", content="hi\n")])
CONFIG = {"sandbox": False, "retry_waits": [0]}


def context_events(tmp_path):
    return [e for e in events(tmp_path) if e["kind"] == "anomaly" and e.get("what") == "context"]


def test_an_unknown_context_size_is_reported_once(tmp_path, fake, spec):
    script, _, _, url = fake  # the fake server has no context endpoint
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", **CONFIG})
    assert r.returncode == 0, r.stdout + r.stderr
    found = context_events(tmp_path)
    assert len(found) == 1, found
    detail = found[0]["detail"]
    assert "32768" in detail.replace(",", "") and "context_tokens" in detail


def test_a_configured_context_size_is_not_reported(tmp_path, fake, spec):
    script, _, _, url = fake
    script += [WRITE, FINISH]
    config = {"url": url, "model": "fake", "context_tokens": 65536, **CONFIG}
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert context_events(tmp_path) == []


def test_a_size_reported_after_the_first_reply_is_used(tmp_path, fake, spec):
    script, seen, before, url = fake  # like LM Studio, which loads an unloaded model on the first request
    before[0] = lambda: PAGES.update({"/api/v0/models/fake": {"loaded_context_length": 65536}})
    script += [WRITE, FINISH]
    r = hank(tmp_path, url, "run", spec, config={"url": url, "model": "fake", **CONFIG})
    assert r.returncode == 0, r.stdout + r.stderr
    assert context_events(tmp_path) == []
    assert [s["max_tokens"] for s in seen] == [8192, 16384]  # a quarter of the assumed size, then of the real one
