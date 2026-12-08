"""Edge cases at finish: with `edge_cases: true`, the finish that would end the run, once its checks pass, is answered
with a fixed list of the inputs checks seldom try (more data than one batch, mixed items, every entry point, each
option with the ones that share its code path...), and the model writes a test for each case that applies, runs it and
fixes the code when it fails; the next finish ends the run. After the self review when both are on. Off by default;
the config can turn it on, and the spec's value wins. Why: on sqlite-extras, 6 of 7 Hank builds failed on a ragged
row past the first batch of 100, and 3 crashed `bulk` on a row that is not ragged, cases no check tried."""

import pytest
from conftest import events, hank
from test_self_review import FINISH, HEAD, edit, results, state, step

EDGE = "EDGE CASES: the checks pass. Before you finish, try to break your change"
CASES = (
    "more data than one batch, page, chunk or buffer",
    "mixed with items it does not",
    "empty input, a single item, empty or missing values",
    "every command, function or entry point that reaches the changed code",
    "each new option together with each existing option that shares its code path",
    "without the new options",
    "fix the code, not the test",
    "One case per test: a test that mixes cases can pass while one of them fails.",
    "A case that fails is a bug to fix, unless the goal says that input must fail: never write or change a test to "
    "expect the failure.",
)


def asked(tmp_path):
    return [e for e in events(tmp_path) if e["kind"] == "edge_cases"]


def test_the_finish_that_ends_the_run_gets_the_edge_cases_once(tmp_path, fake, spec):
    script, seen, _, url = fake
    edit(spec, edge_cases=True)
    script += [
        FINISH,  # 1: refused by the checks
        step("write_file", path="hello.txt", content="hi\n"),  # 2
        FINISH,  # 3: the checks pass: the edge cases
        FINISH,  # 4: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert out[1].startswith("FINISH REFUSED: checks fail"), out[1]
    message = out[3]
    assert message.startswith(EDGE), message
    for case in CASES:
        assert case in message, case
    assert "hello.txt" in message, "it names the files the run changed"
    assert len(seen) == 4 and state(tmp_path)["status"] == "done"
    assert [e["files"] for e in asked(tmp_path)] == [1]


def test_after_the_self_review_when_both_are_on(tmp_path, fake, spec):
    script, seen, _, url = fake
    edit(spec, self_review=True, edge_cases=True)
    script += [step("write_file", path="hello.txt", content="hi\n"), FINISH, FINISH, FINISH]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert out[2].startswith(HEAD) and out[3].startswith(EDGE), (out[2][:80], out[3][:80])
    assert len(seen) == 4 and state(tmp_path)["status"] == "done"


@pytest.mark.parametrize(
    ("in_spec", "in_config", "on"),
    [(None, None, False), (None, True, True), (False, True, False)],
    ids=["default-off", "config-on", "spec-off-wins"],
)
def test_off_by_default_the_config_turns_it_on_and_the_spec_wins(tmp_path, fake, spec, in_spec, in_config, on):
    script, seen, _, url = fake
    if in_spec is not None:
        edit(spec, edge_cases=in_spec)
    config = {"url": url, "model": "fake", "sandbox": False}
    if in_config is not None:
        config["edge_cases"] = in_config
    script += [step("write_file", path="hello.txt", content="hi\n"), FINISH, FINISH]
    r = hank(tmp_path, url, "run", spec, config=config)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(seen) == (3 if on else 2)
    assert len(asked(tmp_path)) == (1 if on else 0)


def test_a_staged_spec_gets_them_once_at_its_last_step(tmp_path, fake, spec):
    script, seen, _, url = fake
    steps = [
        {"goal": "Create a.txt containing a.", "checks": [{"name": "a", "cmd": "grep -q a a.txt"}]},
        {"goal": "Create b.txt containing b.", "checks": [{"name": "b", "cmd": "grep -q b b.txt"}]},
    ]
    edit(spec, edge_cases=True, goal="Write two files.", steps=steps, checks=[{"name": "all", "cmd": "cat a.txt"}])
    script += [
        step("write_file", path="a.txt", content="a\n"),  # 1
        FINISH,  # 2: step 1 done: no edge cases yet
        step("write_file", path="b.txt", content="b\n"),  # 3
        FINISH,  # 4: the last step: the edge cases
        FINISH,  # 5: done
    ]
    r = hank(tmp_path, url, "run", spec)
    assert r.returncode == 0, r.stdout + r.stderr
    out = results(seen)
    assert not out[2].startswith(EDGE) and out[4].startswith(EDGE), out[4][:80]
    assert "a.txt" in out[4] and "b.txt" in out[4], "the files of the whole run"
    assert len(seen) == 5 and len(asked(tmp_path)) == 1
