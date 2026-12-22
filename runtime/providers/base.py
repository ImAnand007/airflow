from __future__ import annotations

from typing import TYPE_CHECKING, Iterator, Protocol, runtime_checkable

from ..actions import Action
from ..snapshot import Snapshot

if TYPE_CHECKING:
    from ..planner import Call


@runtime_checkable
class Brain(Protocol):
    cloud: bool
    sees_content: bool
    last: Call

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        """Yield the actions of a reply as their lines complete."""
        ...


@runtime_checkable
class RoutedBrain(Brain, Protocol):
    provider: str
    model: str
    route: str
    selected_model: str | None
    escalated: str | None
    limited_reasoning: bool


@runtime_checkable
class Provider(Protocol):
    name: str

    def usable(self) -> bool:
        """Whether this provider can be used on this machine right now."""
        ...

    def brain(self) -> Brain:
        """The brain for this provider. Raises BrainError when it cannot be built."""
        ...

    def warm(self) -> None:
        """Start a waiting program, if this provider has one. Never raises."""
        ...
