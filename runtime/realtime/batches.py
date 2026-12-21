from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..actions import Action, ParseError
from ..guide import policy
from ..result import Result
from . import settings
from .lines import ReferenceError, within_limit

Parse = Callable[[str], Action | None]
Perform = Callable[[str, Action], Result | None]


@dataclass(frozen=True)
class BatchGuards:
    is_stopped: Callable[[], bool]
    is_guided: Callable[[], bool]


@dataclass(frozen=True)
class BatchOutcome:
    result: str
    executed: int


class LineBatch:
    def __init__(self, parse: Parse, perform: Perform, guards: BatchGuards) -> None:
        self._parse = parse
        self._perform = perform
        self._guards = guards

    def run(self, raw_lines: Sequence[str]) -> BatchOutcome:
        """Run at most the shared chain limit, never past an error, stop or guide change."""
        guided = self._guards.is_guided()
        executed = 0

        for raw in within_limit(raw_lines):
            fault = self._fault_before(guided)
            if fault is not None:
                return BatchOutcome(fault, executed)

            try:
                action = self._parse(raw)
            except (ReferenceError, ParseError):
                return BatchOutcome(settings.result("failed"), executed)

            if action is None:
                continue

            fault = self._fault_before(guided)
            if fault is not None:
                return BatchOutcome(fault, executed)

            refusal = self._refusal(action)
            if refusal is not None:
                return BatchOutcome(refusal, executed)

            result = self._perform(raw, action)
            executed += 1
            fault = self._fault_after(result, guided)
            if fault is not None:
                return BatchOutcome(fault, executed)

        return BatchOutcome(settings.result("done"), executed)

    def _fault_before(self, guided: bool) -> str | None:
        if self._guards.is_stopped():
            return settings.result("interrupted")
        if self._guards.is_guided() != guided:
            return settings.result("failed")
        return None

    def _fault_after(self, result: Result | None, guided: bool) -> str | None:
        if self._guards.is_stopped():
            return settings.result("interrupted")
        if self._guards.is_guided() != guided:
            return settings.result("failed")
        if result is not None and not result.ok:
            return f"{settings.result('failed')}: {result.detail or result.status}"
        return None

    def _refusal(self, action: Action) -> str | None:
        if not self._guards.is_guided():
            return None

        decision = policy.allows(action)
        if decision.allowed:
            return None

        return f"{settings.result('failed')}: {decision.reason}"
