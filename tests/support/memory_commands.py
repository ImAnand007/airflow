from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from runtime import preferences
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

REMEMBER = "remember that project name is maple"
ASK = "what is the value of my project name"
EDIT = "update the fact project name to oak"
FORGET = "forget the fact project name"
CLEAR = "clear all memory"
NOTES = 'open_app "Notes"'
LINE = 'open_url "https://calendar.google.com"'

Build = Callable[..., tuple[LiveCommand, FakeExecutor]]


class FakeAliasMemory:
    def __init__(self) -> None:
        self.aliases: dict[str, str] = {}
        self.teaches: list[str] = []
        self.forgets: list[tuple[str, str]] = []

    def teach(self, text: str, code: str, resolver: Callable[[str, str], str | None]) -> str | None:
        """Record a legacy alias when its target resolves."""
        self.teaches.append(text)
        line = resolver("google calendar", code)
        if line is None:
            return None
        self.aliases["calendario"] = line
        return line

    def forget(self, name: str, code: str) -> bool:
        """Forget a legacy alias and report whether it existed."""
        self.forgets.append((name, code))
        return self.aliases.pop(name, None) is not None

    def note_use(self, name: str, code: str) -> None:
        """Ignore alias use in these tests."""
        return None


class AliasRouter(FakeRouter):
    def __init__(self, target: str | None) -> None:
        super().__init__({})
        self._memory = FakeAliasMemory()
        self.target = target

    def resolve(self, words: str, code: str) -> str | None:
        """Resolve every legacy alias target to the configured line."""
        return self.target


@pytest.fixture
def recall_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Point recall at a temporary file for one test."""
    path = tmp_path / "recall.json"
    monkeypatch.setenv("FREEFALL_RECALL", str(path))
    yield str(path)


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    """Reset saved preferences around each test."""
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def build(recall_file: str) -> Iterator[Build]:
    """Build live commands with fake collaborators and close them after each test."""
    commands: list[LiveCommand] = []

    def make(table: dict[str, list[tuple[int, str, str, str, str]]] | None = None,
             router: FakeRouter | None = None, *, dry_run: bool = False) -> tuple[LiveCommand, FakeExecutor]:
        executor = FakeExecutor(dry_run=dry_run)
        command = LiveCommand(FakeSession(), executor, router=router or FakeRouter(table or {}),
                              log=lambda *_: None, decide=lambda _: None)
        commands.append(command)
        return command, executor

    yield make
    for command in commands:
        command.close()
