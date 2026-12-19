from pathlib import Path

import pytest

from runtime import cloud, server, wire


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    for name in ("FREEFALL_CLOUD", "CHE_CLOUD", "FREEFALL_PLANNER", "CHE_PLANNER"):
        monkeypatch.delenv(name, raising=False)

    return path


def test_account_only_change_keeps_an_explicit_cloud_off(settings_file: Path) -> None:
    store = server.SettingsStore()
    store.apply(wire.Changes(cloud="off"))

    answer = store.apply(wire.Changes(account="claude"))

    assert cloud.chosen(str(settings_file)) is False
    assert answer.cloud == "off"
    assert answer.account == "claude"


def test_an_explicit_cloud_opt_in_lifts_the_saved_off_choice(settings_file: Path) -> None:
    store = server.SettingsStore()
    store.apply(wire.Changes(cloud="off"))

    answer = store.apply(wire.Changes(account="claude", cloud="auto"))

    assert cloud.chosen(str(settings_file)) is True
    assert answer.cloud == "auto"


def test_naming_an_account_without_a_cloud_choice_stays_consent(settings_file: Path) -> None:
    store = server.SettingsStore()

    answer = store.apply(wire.Changes(account="claude"))

    assert cloud.allowed(environ={}, path=str(settings_file), key_stored=lambda: False) is True
    assert answer.cloud == "auto"


def test_switching_to_no_account_turns_off_cloud(settings_file: Path) -> None:
    store = server.SettingsStore()
    store.apply(wire.Changes(cloud="auto"))

    answer = store.apply(wire.Changes(account="none"))

    assert cloud.chosen(str(settings_file)) is False
    assert answer.cloud == "off"
