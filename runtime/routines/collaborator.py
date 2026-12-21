from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from ..live_types import LiveReport, _ActionResult
from ..snapshot import Snapshot

if TYPE_CHECKING:
    from ..executor import Executor
    from ..session import Session
    from .voice import Routines


class RoutineCommand(Protocol):
    """What the routines layer needs from a live command, with nothing private reached into."""

    ex: Executor
    results: list[_ActionResult]
    refused: bool
    halted: str | None
    risky: bool
    t_ref: float | None
    sent_bundle_id: str | None
    site: str | None
    session: Session
    pre_snap: Snapshot | None
    _routines: Routines | None

    def _local_answer(self, report: LiveReport, answer: str) -> LiveReport: ...

    def _same_front_app(self, bundle_id: str) -> bool: ...

    def _drain(self) -> None: ...

    def _hold(self) -> None: ...

    def notify(self, kind: str, **kwargs: object) -> None: ...
