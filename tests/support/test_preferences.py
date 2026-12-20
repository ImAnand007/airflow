"""The user's saved preferences: the switches and their own private apps and sites."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime import preferences


@pytest.fixture(autouse=True)
def clean():
    preferences.reset()
    yield
    preferences.reset()


def settings_file(tmp_path):
    return str(tmp_path / "settings.json")


def test_a_missing_file_gives_the_defaults(tmp_path):
    saved = preferences.load(str(tmp_path / "missing.json"))

    assert saved == preferences.Preferences()
    assert preferences.background_enabled(False) is False
    assert preferences.show_targets(True) is True
    assert preferences.look(False) is False


def test_saving_leaves_the_keys_other_parts_keep(tmp_path):
    path = settings_file(tmp_path)
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"mode": "wake", "cloud": False}, file)

    preferences.save(preferences.Preferences(background=True, show_targets=False, look=True), path)

    with open(path, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["mode"] == "wake" and saved["cloud"] is False
    assert saved["background"] is True and saved["show_targets"] is False
    assert saved["look"] is True


def test_a_file_that_still_says_speak_answers_loads_without_it(tmp_path) -> None:
    path = settings_file(tmp_path)
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"background": True, "speak_answers": True, "look": True}, file)

    saved = preferences.load(path)

    assert saved.background is True and saved.look is True
    assert not hasattr(saved, "speak_answers")

    preferences.save(saved, path)
    with open(path, encoding="utf-8") as file:
        assert json.load(file)["speak_answers"] is True


def test_the_saved_switch_wins_over_the_shipped_default(tmp_path):
    path = settings_file(tmp_path)
    preferences.save(preferences.Preferences(background=True), path)

    assert preferences.background_enabled(False) is True
    assert preferences.current().background is True


def test_the_look_switch_is_saved_and_read_back(tmp_path):
    path = settings_file(tmp_path)

    preferences.save(preferences.Preferences(look=True), path)

    assert preferences.load(path).look is True
    assert preferences.look(False) is True


def test_the_shipped_default_is_used_for_look_until_the_person_chooses(tmp_path):
    preferences.load(str(tmp_path / "missing.json"))

    assert preferences.look(False) is False
    assert preferences.look(True) is True


def test_an_app_and_a_site_are_added_once_and_removed(tmp_path):
    path = settings_file(tmp_path)

    preferences.add_private("app", " com.Example.App ", path)
    preferences.add_private("app", "com.example.app", path)
    preferences.add_private("site", "Example.COM", path)
    assert preferences.current().private_apps == ("com.example.app",)
    assert preferences.current().private_sites == ("example.com",)

    preferences.remove_private("site", "example.com", path)
    assert preferences.current().private_sites == ()


def test_a_value_that_is_not_a_bundle_id_or_a_host_is_refused_and_not_saved(tmp_path):
    path = settings_file(tmp_path)

    with pytest.raises(ValueError):
        preferences.add_private("app", "not an app", path)
    with pytest.raises(ValueError):
        preferences.add_private("site", "https://example.com/a", path)

    assert not (tmp_path / "settings.json").exists()


def test_a_hand_edited_file_keeps_only_the_values_it_can_read(tmp_path):
    path = settings_file(tmp_path)
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"background": "yes", "look": "yes", "private_apps": ["com.example.app", "nah", 4],
                   "private_sites": ["example.com"]}, file)

    saved = preferences.load(path)

    assert saved.background is None
    assert saved.look is None
    assert saved.private_apps == ("com.example.app",)
    assert saved.private_sites == ("example.com",)


def test_browser_commands_is_off_by_default_and_on_a_legacy_file(tmp_path: Path) -> None:
    path = settings_file(tmp_path)
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"background": True, "look": True}, file)

    saved = preferences.load(path)

    assert saved.browser_commands is None
    assert preferences.browser_commands() is False


def test_browser_commands_is_saved_and_read_back(tmp_path: Path) -> None:
    path = settings_file(tmp_path)

    preferences.save(preferences.Preferences(browser_commands=True), path)

    assert preferences.load(path).browser_commands is True
    assert preferences.browser_commands() is True


def test_browser_commands_that_is_not_a_boolean_stays_off(tmp_path: Path) -> None:
    path = settings_file(tmp_path)
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"browser_commands": "yes"}, file)

    saved = preferences.load(path)

    assert saved.browser_commands is None
    assert preferences.browser_commands() is False


def test_the_judge_and_recording_defaults_are_used_until_the_person_chooses(tmp_path: Path) -> None:
    preferences.load(str(tmp_path / "missing.json"))

    assert preferences.judge(True) is True and preferences.judge(False) is False
    assert preferences.judge_model("shipped/model") == "shipped/model"
    assert preferences.look_strict(True) is True and preferences.look_strict(False) is False
    assert preferences.idle_release() is True and preferences.metrics() is True


def test_the_judge_and_recording_preferences_are_saved_and_read_back(tmp_path: Path) -> None:
    path = settings_file(tmp_path)

    preferences.save(preferences.Preferences(judge=False, judge_model="groq:fast-judge", look_strict=True,
                                             idle_release=False, metrics=False), path)
    saved = preferences.load(path)

    assert (saved.judge, saved.judge_model) == (False, "groq:fast-judge")
    assert (saved.look_strict, saved.idle_release, saved.metrics) == (True, False, False)
    assert preferences.judge(True) is False and preferences.judge_model("shipped/model") == "groq:fast-judge"
    assert preferences.look_strict(False) is True
    assert preferences.idle_release() is False and preferences.metrics() is False
