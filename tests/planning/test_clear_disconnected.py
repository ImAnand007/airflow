from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import me, support
from runtime.executor import DONE
from runtime.intelligence.connection import Connection
from runtime.live import LiveCommand
from runtime.plancache import VERSION, PlanCache
from tests.commands.test_live import FakeExecutor, FakeRouter, FakeSession


@pytest.fixture
def plans_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "plans.json"
    monkeypatch.setenv("FREEFALL_PLANS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "0")
    monkeypatch.setenv("FREEFALL_PLANNER", "none")
    yield path


def make_live(forget_count: int = 0) -> tuple[LiveCommand, list[int]]:
    forget_calls: list[int] = []

    def forget() -> int:
        forget_calls.append(1)
        return forget_count

    live = LiveCommand(
        FakeSession(),
        FakeExecutor(),
        router=FakeRouter({}),
        log=lambda *_: None,
        decide=lambda note: None,
        forget=forget,
        vault_factory=lambda: me.Vault({}),
    )
    return live, forget_calls


def store_plans(path: Path, count: int) -> None:
    cache = PlanCache(str(path))
    for index in range(count):
        cache.learn(
            f"open profile {index}",
            "github.com",
            "en",
            [{"line": 'open_url "https://github.com/profile"', "status": DONE}],
            "https://github.com/",
            "https://github.com/profile",
        )


def test_disconnected_clear_history_removes_stored_plans_and_counts_them(
    tmp_path: Path, plans_path: Path,
) -> None:
    store_plans(plans_path, 2)
    live, forget_calls = make_live(forget_count=3)
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append)
    connection.refresh()
    live.last_run = object()

    entries = live.clear_history()

    assert live.cloud is None and live.plans is None
    assert entries == 2 + 1 + 3
    assert forget_calls == [1]
    assert warnings == []
    assert PlanCache(str(plans_path)).items() == []
    live.close()


def test_clearing_while_disconnected_leaves_no_plans_for_a_later_restart(
    tmp_path: Path, plans_path: Path,
) -> None:
    store_plans(plans_path, 2)
    first_live, _ = make_live()
    Connection(first_live, tmp_path, lambda message: None).refresh()

    first_live.clear_history()
    first_live.close()

    second_live, _ = make_live()
    Connection(second_live, tmp_path, lambda message: None).refresh()
    reconnected = PlanCache(str(plans_path))

    assert second_live.plans is None
    assert reconnected.items() == []
    assert reconnected.lookup("open profile 0", "github.com", "en", "") is None
    second_live.close()


def test_disconnected_connection_does_not_create_or_load_a_plans_cache(
    tmp_path: Path, plans_path: Path,
) -> None:
    live, _ = make_live()
    connection = Connection(live, tmp_path, lambda message: None)

    connection.refresh()

    assert live.plans is None
    assert live.plans_path == str(plans_path)
    assert not plans_path.exists()
    live.close()


def test_clear_history_clears_explicitly_configured_plans_without_a_connection(plans_path: Path) -> None:
    store_plans(plans_path, 1)
    live, _ = make_live()

    entries = live.clear_history()

    assert entries == 1
    assert PlanCache(str(plans_path)).items() == []
    live.close()


def test_clear_history_without_configured_storage_leaves_the_default_plans_file_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FREEFALL_PLANS", raising=False)
    monkeypatch.delenv("CHE_PLANS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    default_path = Path(support.user_file("plans.json"))
    live, _ = make_live(forget_count=1)

    entries = live.clear_history()

    assert entries == 1
    assert not default_path.exists()
    live.close()


def test_clear_history_ignores_a_missing_stored_plans_file(
    tmp_path: Path, plans_path: Path,
) -> None:
    live, _ = make_live(forget_count=2)
    Connection(live, tmp_path, lambda message: None).refresh()

    entries = live.clear_history()

    assert entries == 2
    assert not plans_path.exists()
    live.close()


def test_clear_history_clears_a_corrupt_stored_plans_file(
    tmp_path: Path, plans_path: Path,
) -> None:
    plans_path.write_text("{ not json", encoding="utf-8")
    live, _ = make_live()
    Connection(live, tmp_path, lambda message: None).refresh()

    entries = live.clear_history()

    assert entries == 0
    assert json.loads(plans_path.read_text(encoding="utf-8")) == {"version": VERSION, "plans": []}
    live.close()
