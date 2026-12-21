from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from ..live_types import LiveReport, _ActionResult
from ..snapshot import Snapshot

if TYPE_CHECKING:
    from ..actions import Action
    from ..addressing import Addressing
    from ..host.base import ScreenReader
    from ..result import Result
    from ..stopflag import StopFlag
    from .voice import Routines


class RoutineExecutor(Protocol):
    """What the routines layer needs from the executor that runs its lines."""

    stop: StopFlag

    def run(self, action: Action, snapshot: Snapshot | None, lang_code: str) -> Result: ...


class RoutineSession(Protocol):
    """What the routines layer needs from the session that reads the screen."""

    reader: ScreenReader


class RoutineCommand(Protocol):
    """What the routines layer needs from a live command, with nothing private reached into."""

    ex: RoutineExecutor
    session: RoutineSession
    addressing: Addressing
    results: list[_ActionResult]
    refused: bool
    halted: str | None
    risky: bool
    t_ref: float | None
    sent_bundle_id: str | None
    site: str | None
    routine_notes: tuple[str, ...]
    pre_snap: Snapshot | None
    _routines: Routines | None

    def _local_answer(self, report: LiveReport, answer: str) -> LiveReport: ...

    def _same_front_app(self, bundle_id: str) -> bool: ...

    def _drain(self) -> None: ...

    def _hold(self) -> None: ...

    def notify(self, kind: str, **kwargs: object) -> None: ...
