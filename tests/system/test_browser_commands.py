from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Iterator

import pytest

from runtime import preferences, server, wire
from tests.support.server_fakes import FakeService
from tests.support.server_harness import Harness


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def settings_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    return path


def test_a_legacy_settings_file_reads_browser_commands_as_off(settings_path: Path) -> None:
    settings_path.write_text(json.dumps({"background": True}), encoding="utf-8")

    store = server.SettingsStore()

    assert store.read().browser_commands is False


def test_browser_commands_is_saved_and_read_back(settings_path: Path) -> None:
    store = server.SettingsStore()

    answer = store.apply(wire.Changes(browser_commands=True))

    assert answer.browser_commands is True
    assert server.SettingsStore().read().browser_commands is True
    with open(settings_path, encoding="utf-8") as file:
        assert json.load(file)["browser_commands"] is True


def test_browser_commands_can_be_turned_off_again(settings_path: Path) -> None:
    store = server.SettingsStore()
    store.apply(wire.Changes(browser_commands=True))

    answer = store.apply(wire.Changes(browser_commands=False))

    assert answer.browser_commands is False
    assert server.SettingsStore().read().browser_commands is False


def test_settings_set_round_trips_browser_commands_through_the_server(settings_path: Path) -> None:
    store = server.SettingsStore()
    with Harness(lambda **kwargs: FakeService(), settings=store) as harness:
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"browser_commands": True}})
        answer = harness.records.wait_for(lambda record: isinstance(record, wire.SettingsChanged))

    assert answer.settings.browser_commands is True
    assert server.SettingsStore().read().browser_commands is True
