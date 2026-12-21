from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..actions import VERBS, Action, ParseError
from ..focus import integration as focus_integration
from ..guide import policy
from ..result import FAILED, Result
from . import settings
from .lines import REFERENCE, ReferenceError, is_annotation, line_limit, within_limit

_TARGET_CHANGING = frozenset({"open_app", "open_url", "open_path", "save"})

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


@dataclass(frozen=True)
class _PreparedLine:
    raw: str
    action: Action | None = None
    is_failed: bool = False


def _prepare_lines(parse: Parse, raw_lines: Sequence[str]) -> list[_PreparedLine] | None:
    if not all(isinstance(raw, str) for raw in raw_lines) or any(REFERENCE.search(raw) for raw in raw_lines):
        return None

    prepared = []
    for raw in raw_lines:
        try:
            action = parse(raw)
        except (ReferenceError, ParseError):
            prepared.append(_PreparedLine(raw, is_failed=True))
            continue

        prepared.append(_PreparedLine(raw, action))
    return prepared


def _is_lease_batch(raw_lines: Sequence[str] | None, prepared: list[_PreparedLine] | None = None) -> bool:
    if not isinstance(raw_lines, Sequence) or isinstance(raw_lines, (str, bytes)) or len(raw_lines) > line_limit():
        return False
    if prepared is not None:
        actions = [line.action for line in prepared if line.action is not None]
        return not any(line.is_failed for line in prepared) and len(actions) >= 2 and not any(
            action.verb in _TARGET_CHANGING for action in actions)

    count = 0
    for raw in raw_lines:
        if not isinstance(raw, str):
            return False
        verb = _line_verb(raw)
        if verb is None:
            continue
        if verb not in VERBS or verb in _TARGET_CHANGING:
            return False
        count += 1
    return count >= 2


def _line_verb(raw: str) -> str | None:
    text = raw.rstrip("\n").strip()
    if not text or text.startswith(("#", "```", "//")):
        return None
    text = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", text)
    match = re.match(r"[a-z_]+", text)
    return match.group(0) if match else ""


def ensure_target(reader: object) -> None:
    """Pin the app in front before a live action when no target is pinned yet."""
    focus_integration.ensure_target(reader)


class LineBatch:
    def __init__(self, parse: Parse, perform: Perform, guards: BatchGuards) -> None:
        self._parse = parse
        self._perform = perform
        self._guards = guards

    def run(self, raw_lines: Sequence[str] | None) -> BatchOutcome:
        """Run at most the chain limit, never past an error, stop or guide change."""
        if raw_lines is None or len(raw_lines) > line_limit():
            return BatchOutcome(settings.result("failed"), 0)

        prepared = None if self._guards.is_stopped() else _prepare_lines(self._parse, raw_lines)
        guided = self._guards.is_guided()
        with focus_integration.lease_batch(_is_lease_batch(raw_lines, prepared)):
            return self._run_lines(raw_lines, guided, prepared)

    def _run_lines(self, raw_lines: Sequence[str], guided: bool,
                   prepared: list[_PreparedLine] | None = None) -> BatchOutcome:
        executed = 0
        for index, raw in enumerate(within_limit(raw_lines)):
            fault = self._fault_before(guided)
            if fault is not None:
                return BatchOutcome(fault, executed)

            if prepared is None:
                try:
                    action = self._parse(raw)
                except (ReferenceError, ParseError):
                    return BatchOutcome(settings.result("failed"), executed)
            else:
                line = prepared[index]
                if line.is_failed:
                    return BatchOutcome(settings.result("failed"), executed)
                action = line.action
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
