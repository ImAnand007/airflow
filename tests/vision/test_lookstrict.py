"""Whether the private-app and sensitive-content gates follow the person's look_strict choice."""
from __future__ import annotations

import pytest

from runtime import picturebudget, preferences
from runtime.fast import config


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def test_look_strict_is_the_shipped_setting_until_the_person_chooses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    assert picturebudget.strict() is True

    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    assert picturebudget.strict() is False


def test_look_strict_follows_the_person_over_the_shipped_setting(monkeypatch, tmp_path) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    preferences.save(preferences.Preferences(look_strict=False), str(tmp_path / "settings.json"))

    assert picturebudget.strict() is False
