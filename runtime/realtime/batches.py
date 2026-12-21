from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..actions import Action, ParseError
from ..guide import policy
from ..result import FAILED, Result
from . import settings
from .lines import ReferenceError, is_annotation, line_limit, within_limit

Parse = Callable[[str], Action | None]
Perform = Callable[[str, Action], Result | None]


@dataclass(frozen=True)
class BatchGuards:
    is_stopped: Callable[[], bool]
    is_guided: Callable[[], bool]
    is_busy: Callable[[], bool] | None = None


@dataclass(frozen=True)
class BatchOutcome:
    result: str
    executed: int


class LineBatch:
    def __init__(self, parse: Parse, perform: Perform, guards: BatchGuards) -> None:
        self._parse = parse
        self._perform = perform
        self._guards = guards

    def run(self, raw_lines: Sequence[str] | None) -> BatchOutcome:
        """Run at most the chain limit, never past an error, stop or guide change."""
        if raw_lines is None or len(raw_lines) > line_limit():
            return BatchOutcome(settings.result("failed"), 0)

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
        if self._guards.is_busy is not None and self._guards.is_busy():
            return settings.result("failed")
        return None

    def _fault_after(self, result: Result | None, guided: bool) -> str | None:
        if self._guards.is_stopped():
            return settings.result("interrupted")
        if self._guards.is_guided() != guided:
            return settings.result("failed")
        if self._guards.is_busy is not None and self._guards.is_busy():
            return settings.result("failed")
        if result is not None and not result.ok:
            return settings.with_detail("failed", result.detail or result.status)
        return None

    def _refusal(self, action: Action) -> str | None:
        if not self._guards.is_guided():
            return None

        decision = policy.allows(action)
        if decision.allowed:
            return None

        return settings.with_detail("failed", decision.reason)


def annotation_failure(action: Action) -> Result | None:
    """The failure for a mark line that is not an annotation, or None when it is one."""
    if is_annotation(action):
        return None
    return Result(FAILED, action.line(), settings.result("annotation_only", verb=action.verb))


def run_mark(raw_lines: Sequence[str], parse: Parse, run: Callable[[Action], Result]) -> Result | None:
    """Run annotation lines in order, returning the first failure or None."""
    if len(raw_lines) > line_limit():
        return Result(FAILED, "", settings.result("too_many_lines"))

    for raw in raw_lines:
        try:
            action = parse(raw)
        except (ReferenceError, ParseError) as error:
            return Result(FAILED, raw, str(error))

        if action is None:
            continue

        failure = annotation_failure(action)
        if failure is not None:
            return failure

        result = run(action)
        if not result.ok:
            return result

    return None
