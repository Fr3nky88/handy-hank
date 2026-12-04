"""Lessons per profile and per model: the small profile's working method, a user's lesson for one model."""

import argparse

import pytest

from handyhank import cli, config, prompts


@pytest.fixture
def system_prompt(tmp_path, monkeypatch, spec):
    """The system prompt `hank run` gives a model of this profile; the run is not started, no model is called."""
    monkeypatch.setattr(prompts, "USER_LESSONS_DIR", tmp_path / "lessons")
    monkeypatch.setattr("handyhank.run.RUNS_DIR", str(tmp_path / "runs"))
    started = []
    monkeypatch.setattr(cli, "guarded", lambda run, st: started.append(st))

    def build(profile, model="fake"):
        entry = {"url": "http://127.0.0.1:9/v1/chat/completions", "model": model, "profile": profile}
        monkeypatch.setitem(config.CFG, "models", {"m": entry})
        monkeypatch.setitem(config.CFG, "default_model", "m")
        cli.cmd_run(argparse.Namespace(spec=spec, background=False))
        system, task = (m["content"] for m in started[-1]["messages"][:2])
        return system + "\n" + task

    return build


def test_a_small_model_gets_the_working_method(system_prompt):
    lesson = system_prompt("small").partition("HOW TO WORK:\n")[2]
    for words in ("update_plan", "one item at a time", "edit_file", "fix forward", "needs no plan"):
        assert words in lesson


def test_a_large_model_does_not(system_prompt):
    prompt = system_prompt("large")
    assert "HOW TO WORK" not in prompt and "fix forward" not in prompt


def test_a_model_lesson_in_the_user_dir_is_picked_up(system_prompt, tmp_path):
    (tmp_path / "lessons").mkdir()
    (tmp_path / "lessons" / "model-fake-7b.md").write_text("- Close every summary with a haiku.\n")
    assert "[model-fake-7b]\n- Close every summary with a haiku." in system_prompt("large", model="fake-7b")


def test_a_model_id_with_a_slash_maps_to_a_flat_lesson_name(system_prompt, tmp_path):
    (tmp_path / "lessons").mkdir()
    (tmp_path / "lessons" / "model-qwen-qwen3-8b.md").write_text("- Answer briefly.\n")
    assert "[model-qwen-qwen3-8b]" in system_prompt("large", model="qwen/qwen3-8b")
