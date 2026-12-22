from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import preferences, server, wire


@pytest.fixture(autouse=True)
def settings_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.delenv("FREEFALL_PLANNER", raising=False)
    monkeypatch.delenv("FREEFALL_CLOUD", raising=False)
    preferences.reset()
    yield path
    preferences.reset()


@pytest.mark.parametrize("account", ["retired-vendor", "retired-vendor:model", "groq:", "two\nlines"])
def test_a_saved_account_this_build_does_not_know_still_gives_settings_the_client_can_read(
        settings_path: Path, account: str) -> None:
    settings_path.write_text(json.dumps({"account": account, "cloud": True}), encoding="utf-8")

    settings = server.SettingsStore().read()

    assert (settings.account, settings.cloud) == ("none", "off")
    assert wire.decode(wire.encode(wire.SettingsChanged(settings))) == wire.SettingsChanged(settings)


def test_a_saved_account_with_its_model_is_reported_as_it_was_chosen(settings_path: Path) -> None:
    settings_path.write_text(json.dumps({"account": "groq:some-model", "cloud": True}), encoding="utf-8")

    settings = server.SettingsStore().read()

    assert (settings.account, settings.cloud) == ("groq:some-model", "auto")
