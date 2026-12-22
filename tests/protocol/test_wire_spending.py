from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import preferences, server, wire
from runtime.longtask import MOST_DOLLARS

REFUSED = [-0.01, 1000.01, float("nan"), float("inf"), float("-inf"), 10 ** 400, True, False, "10", None, [10]]


@pytest.fixture(autouse=True)
def settings_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    preferences.reset()
    yield path
    preferences.reset()


@pytest.mark.parametrize("dollars", [0, 0.5, 10, 1000])
def test_the_spending_limit_round_trips_through_a_change(dollars: float) -> None:
    record = wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"most_usd": dollars}}))

    assert record == wire.SettingsSet(wire.Changes(most_usd=float(dollars)))
    assert wire.decode(wire.encode(record)) == record


@pytest.mark.parametrize("dollars", REFUSED)
def test_a_spending_limit_that_is_not_an_accepted_amount_is_refused(dollars: object) -> None:
    with pytest.raises(wire.WireError):
        wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"most_usd": dollars}}))


@pytest.mark.parametrize("dollars", REFUSED)
def test_a_spending_limit_that_is_not_an_accepted_amount_is_dropped_from_the_file(
        settings_path: Path, dollars: object) -> None:
    settings_path.write_text(json.dumps({"most_usd": dollars}), encoding="utf-8")

    assert preferences.load().most_usd is None
    assert preferences.most_usd(10.0) == 10.0


def test_a_settings_record_without_a_spending_limit_reads_the_shipped_amount() -> None:
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')

    assert record.settings.most_usd == MOST_DOLLARS


@pytest.mark.parametrize("dollars", [0.0, 25.0])
def test_the_store_saves_the_spending_limit_and_reports_it_after_a_reload(dollars: float) -> None:
    store = server.SettingsStore()

    assert store.read().most_usd == MOST_DOLLARS
    assert store.apply(wire.Changes(most_usd=dollars)).most_usd == dollars
    assert server.SettingsStore().read().most_usd == dollars


def test_another_change_leaves_the_saved_spending_limit_alone() -> None:
    store = server.SettingsStore()
    store.apply(wire.Changes(most_usd=5.0))

    assert store.apply(wire.Changes(metrics=False)).most_usd == 5.0
