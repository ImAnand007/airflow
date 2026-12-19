from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

from desktop.application import menubar
from runtime import look, preferences, privacy, target


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def write_settings(path, document: dict) -> None:
    path.write_text(json.dumps(document), encoding="utf-8")


def test_saved_privacy_settings_are_loaded_for_the_menu_service(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    write_settings(path, {
        "background": True,
        "show_targets": False,
        "look": True,
        "private_apps": ["com.example.app"],
        "private_sites": ["example.com"],
    })
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)

    menubar.load_preferences()

    assert preferences.current().private_apps == ("com.example.app",)
    assert privacy.is_private(None, "com.example.app") is True
    assert privacy.is_private("https://www.example.com/page", "com.apple.Safari") is True
    assert target.is_enabled() is True
    assert privacy.targets_shown() is False
    assert look.is_enabled() is True


def test_loading_keeps_settings_already_changed_in_this_process(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    preferences.save(preferences.Preferences(background=True, private_sites=("kept.example",)), str(path))
    write_settings(path, {"background": False, "private_sites": ["file.example"]})

    menubar.load_preferences()

    assert preferences.current().private_sites == ("kept.example",)
    assert preferences.background_enabled(False) is True


def test_loading_again_does_not_reread_the_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    write_settings(path, {"private_sites": ["first.example"], "look": True})
    menubar.load_preferences()
    write_settings(path, {"private_sites": ["second.example"], "look": False})

    menubar.load_preferences()

    assert preferences.current().private_sites == ("first.example",)
    assert preferences.look(False) is True


def test_a_missing_file_leaves_the_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "missing.json"))

    menubar.load_preferences()

    assert preferences.current() == preferences.Preferences()
