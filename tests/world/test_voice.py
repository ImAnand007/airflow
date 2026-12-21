from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.lang import document
from runtime.snapshot import Element
from runtime.world import store
from runtime.world.schema import App, World
from runtime.world.voice import turn
from tests.world.settings import APP, TABS, Settings


class Command:
    """What a live command gives to learn an app: its reader, its executor and its answer."""

    halted = False
    addressing = SimpleNamespace(ignores=lambda text, steps, is_final: False)
    guide = SimpleNamespace(is_active=lambda: False)

    def __init__(self, app: Settings) -> None:
        self.ex = app
        app.stop, app.dry_run = SimpleNamespace(is_set=lambda: False), False
        reader = SimpleNamespace(front=lambda: {"bundle_id": APP, "name": "Settings"}, pump=app.pump)
        self.told: list[tuple[str, str]] = []
        self.session = SimpleNamespace(reader=reader, _read_front=lambda heard: app.look())

    def _drain(self) -> None:
        return None

    def notify(self, kind: str, message: str) -> None:
        self.told.append((kind, message))

    def _local_answer(self, report: object, answer: str) -> str:
        return answer


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(tmp_path / "world.yaml"))


def learn(app: Settings) -> str:
    return turn(Command(app), "learn this app", "en", None)


def test_the_menus_of_an_app_without_tabs_are_learned_and_none_is_pressed() -> None:
    app = Settings({"Only": {}}, "Only", kind="button")
    app.extra = [Element(0, "AXMenuItem", "menu", "File > New Window", shortcut="cmd+n")]

    assert learn(app) == document("en")["world"]["learned"]
    assert store.load().apps[APP] == App(APP, "Settings", commands={"File > New Window": "cmd+n"})
    assert app.ran == []


def test_what_was_known_of_an_app_is_kept_when_it_is_learned_again() -> None:
    store.save(World({APP: App(APP, "Settings", {"key cmd+f": ('textfield "Search"',)}, {"File > Find": "cmd+f"})}))

    learn(Settings(TABS, "Power"))

    known = store.load().apps[APP]
    assert {"key cmd+f", 'press tab "Layout"'} <= known.effects.keys()
    assert known.commands == {"File > Find": "cmd+f"}


def test_an_app_that_shows_nothing_to_learn_says_so_and_stores_nothing() -> None:
    assert learn(Settings({"Only": {}}, "Only", kind="button")) == document("en")["world"]["nothing"]
    assert store.load() == World()


def test_a_file_that_is_not_safe_to_write_is_told_and_does_not_fail_the_command(tmp_path: Path) -> None:
    (tmp_path / "world.yaml").mkdir()
    command = Command(Settings(TABS, "Power"))

    answer = turn(command, "learn this app", "en", None)

    assert answer == "" and [kind for kind, _ in command.told] == ["error"]
