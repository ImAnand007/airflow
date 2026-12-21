from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from ..backgroundedit import Accessibility as Accessibility
from ..capabilities import BackgroundOperation
from ..effects import Effect
from ..target import Target


ACCEPTED = "accepted by the app; no change was read back"


class Events(Protocol):
    def press(self, combo: str, pid: int) -> bool:
        """Press a key combo for one process; True when it was posted."""
        ...

    def type_text(self, text: str, pid: int) -> bool:
        """Type text for one process; True when it was posted."""
        ...

    def click(self, x: float, y: float, pid: int, count: int = 1, button: str = "left") -> bool:
        """Click at a point for one process, never the session stream; True when posted."""
        ...

    def wheel(self, dy: float, pid: int) -> bool:
        """Turn the wheel for one process in small steps, never the session stream; True when posted."""
        ...

    def screen_height(self) -> float:
        """The height of the main screen in points, for the distance of a scroll."""
        ...


class Reader(Protocol):
    def pump(self, seconds: float = 0.05) -> None:
        """Let the platform deliver pending notifications for a moment."""
        ...


class Control(Protocol):
    handle: object | None
    frame: list[float] | None


@dataclass(frozen=True)
class Request:
    target: Target
    operation: BackgroundOperation
    handle: object | None = None
    frame: tuple[float, float, float, float] | None = None
    text: str | None = None
    combo: str | None = None
    direction: str = ""

    @property
    def pid(self) -> int:
        """The process the delivery is for."""
        return self.target.pid

    @property
    def bundle_id(self) -> str:
        """The application the delivery is for."""
        return self.target.bundle_id


STOPPED_DETAIL = "stopped"


@dataclass(frozen=True)
class Delivery:
    via: str
    ok: bool
    detail: str = ""
    is_final: bool = False
    target_gone: bool = False
    is_stopped: bool = False
    effect: Effect | None = None

    def __post_init__(self) -> None:
        if self.effect is None:
            object.__setattr__(self, "effect", inferred_effect(self))

    @property
    def verified(self) -> bool:
        """Whether the delivery's effect was positively verified."""
        return self.effect is Effect.VERIFIED


def inferred_effect(delivery: Delivery) -> Effect:
    """The effect implied by the delivery fields when a producer set no explicit effect."""
    if delivery.is_stopped:
        return Effect.STOPPED
    if not delivery.ok:
        return Effect.REJECTED
    if delivery.detail:
        return Effect.UNCERTAIN

    return Effect.VERIFIED


def stopped_delivery(via: str, detail: str = STOPPED_DETAIL) -> Delivery:
    """The delivery for a strategy interrupted by the user's stop."""
    return Delivery(via, False, detail, is_final=True, is_stopped=True, effect=Effect.STOPPED)


@dataclass(frozen=True)
class Ports:
    accessibility: Accessibility
    reader: Reader
    events: Events | None
    should_stop: Callable[[], bool]


class Strategy(Protocol):
    name: str

    def attempt(self, request: Request, ports: Ports) -> Delivery | None:
        """Deliver inside the target process, or None when this strategy does not apply."""
        ...
