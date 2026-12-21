from __future__ import annotations

from typing import Protocol

from ..live_types import LiveReport, _ActionResult


class RoutineCommand(Protocol):
    """What the routines layer needs from a live command, with nothing private reached into."""

    ex: object
    results: list[_ActionResult]
    refused: bool
    halted: str | None
    risky: bool
    t_ref: float | None
    sent_bundle_id: str
    site: str | None
    session: object
    pre_snap: object | None
    _routines: object | None

    def _local_answer(self, report: LiveReport, answer: str) -> LiveReport: ...

    def _same_front_app(self, bundle_id: str) -> bool: ...

    def _drain(self) -> None: ...

    def _hold(self) -> None: ...

    def notify(self, kind: str, **kwargs: object) -> None: ...
