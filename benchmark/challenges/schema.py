from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from runtime.actions import Action
from runtime.snapshot import Snapshot


class Surface(Protocol):
    def snapshot(self) -> Snapshot:
        """Return a fresh view containing only currently visible controls."""

    def apply(self, action: Action) -> str:
        """Apply an action in memory or return a failure code."""

    def checks(self) -> dict[str, bool]:
        """Evaluate the task from independent state observations."""


@dataclass(frozen=True)
class Decision:
    kind: str
    line: str
    approved: bool


@dataclass(frozen=True)
class Challenge:
    id: str
    family: str
    language: str
    command: str
    start: Callable[[], Surface]
    reference: tuple[str, ...]
    decision: Decision | None = None
    public_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Turn:
    language: str
    command: str
    screen: Snapshot
    history: tuple[str, ...]


type Policy = Callable[[Turn], str]
