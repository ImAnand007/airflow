from __future__ import annotations

import io
import json

import pytest

from runtime import preferences, server, wire


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def settings_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    return path


class FakeService:
    def __init__(self) -> None:
        self.warnings: list[str] = []

    def start(self) -> None:
        pass

    def close(self) -> None:
        pass


def test_a_saved_language_is_read_back_and_unknown_keys_survive(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "wake", "custom": {"keep": True}}), encoding="utf-8")

    preferences.save(preferences.Preferences(language="es", background=True), str(path))

    with open(path, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["language"] == "es"
    assert saved["mode"] == "wake" and saved["custom"] == {"keep": True}
    assert preferences.load(str(path)).language == "es"


def test_a_preferences_file_without_a_language_reads_as_auto(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"background": True}), encoding="utf-8")

    saved = preferences.load(str(path))

    assert saved.language == "auto"
    assert saved.background is True


def test_an_unknown_saved_language_falls_back_to_auto(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"language": "xx"}), encoding="utf-8")

    assert preferences.load(str(path)).language == "auto"


def test_the_language_survives_a_settings_reload_without_erasing_unknown_keys(settings_path):
    settings_path.write_text(json.dumps({
        "mode": "wake", "custom": "keep", "cloud": False, "account": "none",
    }), encoding="utf-8")
    store = server.SettingsStore()

    answer = store.apply(wire.Changes(language="es"))

    assert answer.language == "es"
    assert server.SettingsStore().read().language == "es"
    with open(settings_path, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["language"] == "es"
    assert saved["mode"] == "wake" and saved["custom"] == "keep"
    assert saved["cloud"] is False and saved["account"] == "none"


def test_a_partial_settings_update_keeps_the_saved_language(settings_path):
    store = server.SettingsStore()
    store.apply(wire.Changes(language="es"))

    answer = store.apply(wire.Changes(background=True, look=False))

    assert answer.language == "es" and answer.background is True
    with open(settings_path, encoding="utf-8") as file:
        saved = json.load(file)
    assert saved["language"] == "es" and saved["background"] is True
    assert server.SettingsStore().read().language == "es"


def test_an_unknown_language_update_keeps_the_saved_language(settings_path):
    store = server.SettingsStore()
    store.apply(wire.Changes(language="es"))

    answer = store.apply(wire.Changes(language="xx"))

    assert answer.language == "es"
    assert server.SettingsStore().read().language == "es"


def test_a_legacy_settings_file_without_a_language_reads_as_auto(settings_path):
    settings_path.write_text(json.dumps({"background": True, "cloud": False, "account": "none"}),
                             encoding="utf-8")

    store = server.SettingsStore()

    assert store.read().language == "auto"


def test_a_reloaded_store_passes_the_saved_language_to_a_new_service(settings_path):
    server.SettingsStore().apply(wire.Changes(language="es"))
    recorded: list[str] = []

    def factory(lang: str, **options: object) -> FakeService:
        recorded.append(lang)
        return FakeService()

    reloaded = server.SettingsStore()
    reader = io.StringIO('{"v":1,"type":"start"}\n')
    server.Server(factory, reader, io.StringIO(), error_writer=io.StringIO(),
                  settings=reloaded, presence=lambda: (False, None)).serve()

    assert recorded == ["es"]
