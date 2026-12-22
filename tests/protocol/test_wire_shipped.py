from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import preferences, server, wire
from runtime.fast import config
from runtime.world import layers, store
from runtime.world.schema import World
from tests.support.server_fakes import FakeService, factory_for
from tests.support.server_harness import Harness
from tests.world.shipping import LABELLED, SHORTCUTS, ship


@pytest.fixture(autouse=True)
def settings_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    ship(monkeypatch, tmp_path, LABELLED, SHORTCUTS)
    preferences.reset()
    yield path
    preferences.reset()


def test_the_choice_round_trips_through_a_change() -> None:
    record = wire.decode('{"v":1,"type":"settings_set","changes":{"shipped_skills":false}}')

    assert record == wire.SettingsSet(wire.Changes(shipped_skills=False))
    assert wire.decode(wire.encode(record)) == record


@pytest.mark.parametrize("chosen", [0, 1, "false", None, [True]])
def test_a_choice_that_is_not_yes_or_no_is_refused_and_dropped_from_the_file(
        settings_path: Path, chosen: object) -> None:
    settings_path.write_text(json.dumps({"shipped_skills": chosen}), encoding="utf-8")

    with pytest.raises(wire.WireError):
        wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"shipped_skills": chosen}}))
    assert preferences.load().shipped_skills is None


@pytest.mark.parametrize("bundled", [True, False])
def test_the_shipped_setting_stands_until_the_person_chooses(monkeypatch: pytest.MonkeyPatch, bundled: bool) -> None:
    monkeypatch.setitem(config(), "world", {"enabled": True, "bundled": bundled})

    assert server.SettingsStore().read().shipped_skills is bundled
    assert (layers.load() != World()) is bundled

    server.SettingsStore().apply(wire.Changes(shipped_skills=not bundled))

    assert server.SettingsStore().read().shipped_skills is not bundled
    assert (layers.load() == World()) is bundled


def test_a_running_core_stops_and_starts_knowing_them_without_a_relaunch() -> None:
    counts = []
    with Harness(factory_for(FakeService()), settings=server.SettingsStore()) as harness:
        for is_wanted in (False, True):
            harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"shipped_skills": is_wanted}})
            harness.pipe.feed({"v": 1, "type": "learned_list"})
            told = harness.records.wait_for(
                lambda record: isinstance(record, wire.Learned) and bool(record.shipped) is is_wanted)
            counts.append(told.shipped)

    assert counts == [0, 2]
    assert store.load() == World()
