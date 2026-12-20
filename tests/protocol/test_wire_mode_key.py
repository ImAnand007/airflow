"""The agent mode and how the person starts speaking are two saved choices that must not collide."""
from __future__ import annotations

import json

import pytest

from runtime import preferences


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_choosing_guide_does_not_reset_the_saved_activation(tmp_path):
    from runtime import activation

    path = str(tmp_path / "settings.json")

    preferences.save(preferences.Preferences(mode="guide"), path)
    activation.save_settings(activation.Settings(mode="always"), path)

    assert preferences.load(path).mode == "guide"
    assert activation.load_settings(path).mode == "always"


def test_choosing_an_activation_does_not_reset_the_saved_agent_mode(tmp_path):
    from runtime import activation

    path = str(tmp_path / "settings.json")

    activation.save_settings(activation.Settings(mode="always"), path)
    preferences.save(preferences.Preferences(mode="guide"), path)

    assert preferences.load(path).mode == "guide"
    assert activation.load_settings(path).mode == "always"


def test_an_old_mode_key_reads_as_the_agent_mode_and_the_default_activation(tmp_path):
    from runtime import activation

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "guide", "background": True}), encoding="utf-8")

    saved = preferences.load(str(path))

    assert saved.mode == "guide" and saved.background is True
    assert activation.load_settings(str(path)).mode == "hold"


def test_saving_an_old_mode_key_migrates_it_without_losing_other_keys(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "guide", "custom": {"keep": True}}), encoding="utf-8")
    preferences.load(str(path))

    preferences.save(preferences.Preferences(mode="guide", background=True), str(path))

    with open(path, encoding="utf-8") as file:
        raw = json.load(file)
    assert raw["agent_mode"] == "guide" and "mode" not in raw
    assert raw["custom"] == {"keep": True} and raw["background"] is True
    assert preferences.load(str(path)).mode == "guide"


def test_a_save_after_a_migration_writes_the_agent_mode_and_the_activation(tmp_path):
    from runtime import activation

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "guide"}), encoding="utf-8")
    preferences.load(str(path))

    preferences.save(preferences.Preferences(mode="guide"), str(path))
    activation.save_settings(activation.Settings(mode="always"), str(path))

    with open(path, encoding="utf-8") as file:
        raw = json.load(file)
    assert raw["agent_mode"] == "guide" and raw["mode"] == "always"


def test_an_activation_value_in_the_old_key_is_left_for_the_activation(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "wake", "custom": True}), encoding="utf-8")
    preferences.load(str(path))

    preferences.save(preferences.Preferences(background=True), str(path))

    with open(path, encoding="utf-8") as file:
        raw = json.load(file)
    assert raw["mode"] == "wake" and raw["custom"] is True


def test_saving_the_activation_migrates_an_old_agent_mode_before_overwriting_the_key(tmp_path):
    from runtime import activation

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "guide", "custom": {"keep": True}}), encoding="utf-8")

    activation.save_settings(activation.Settings(mode="always"), str(path))

    with open(path, encoding="utf-8") as file:
        raw = json.load(file)
    assert raw["agent_mode"] == "guide" and raw["mode"] == "always"
    assert raw["custom"] == {"keep": True} and preferences.load(str(path)).mode == "guide"
