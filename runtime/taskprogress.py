from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .actiontiming import is_effective_action
from .actions import VERBS, ParseError, parse_line
from .progress.tracker import UNVERIFIED
from .result import DONE, FAILED, REFUSED, STALE

MINIMUM_RECEIPTS = 2
MAXIMUM_LISTED_TYPES = 4
TRACKED_STATUSES = frozenset((DONE, FAILED, REFUSED, STALE))
NOT_A_COMPLETION_CLAIM = "Task receipts (not proof of completion)"


@dataclass(frozen=True)
class _Receipt:
    verb: str
    status: str
    source: str | None


@dataclass(frozen=True)
class _Progress:
    completed: tuple[tuple[str, int], ...]
    failed: tuple[tuple[str, int], ...]
    refused: tuple[tuple[str, int], ...]
    stale: tuple[tuple[str, int], ...]
    last_effective: str
    no_effect_steps: int
    is_unverified: bool


def prompt_line(report: object) -> str:
    """Return one bounded progress line from executor receipts, or "" for short or no progress.

    Args:
        report: A task report whose actions hold typed line and status receipts.

    Returns:
        One deterministic prompt line without action arguments, or an empty string.
    """
    receipts = _receipts(report)
    if len(receipts) < MINIMUM_RECEIPTS:
        return ""

    progress = _read_progress(receipts, report)

    return _render(progress)


def _receipts(report: object) -> list[_Receipt]:
    actions = getattr(report, "actions", None)
    if isinstance(actions, (str, bytes)) or not isinstance(actions, Sequence):
        return []

    receipts: list[_Receipt] = []
    for entry in actions:
        receipt = _read_receipt(entry)
        if receipt is not None:
            receipts.append(receipt)

    return receipts


def _read_receipt(entry: object) -> _Receipt | None:
    if not isinstance(entry, Mapping):
        return None

    status = entry.get("status")
    line = entry.get("line")
    if not isinstance(status, str) or status not in TRACKED_STATUSES:
        return None
    if not isinstance(line, str) or not line or "\n" in line or "\r" in line:
        return None

    verb = _verb_of(line)
    if verb is None:
        return None

    source = entry.get("source")

    return _Receipt(verb=verb, status=status, source=source if isinstance(source, str) else None)


def _verb_of(line: str) -> str | None:
    try:
        action = parse_line(line)
    except ParseError:
        return None
    if action is None or action.verb not in VERBS:
        return None

    return action.verb


def _read_progress(receipts: Sequence[_Receipt], report: object) -> _Progress:
    counts = {status: Counter() for status in TRACKED_STATUSES}
    last_effective = ""
    for receipt in receipts:
        counts[receipt.status][receipt.verb] += 1
        if is_effective_action(receipt.status, receipt.verb, receipt.source):
            last_effective = receipt.verb

    error = getattr(report, "error", "")

    return _Progress(
        completed=_ordered(counts[DONE]),
        failed=_ordered(counts[FAILED]),
        refused=_ordered(counts[REFUSED]),
        stale=_ordered(counts[STALE]),
        last_effective=last_effective,
        no_effect_steps=_non_negative_int(getattr(report, "no_effect_steps", 0)),
        is_unverified=isinstance(error, str) and error == UNVERIFIED,
    )


def _ordered(counts: Counter[str]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])))


def _non_negative_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0

    return value if value > 0 else 0


def _render(progress: _Progress) -> str:
    sections = [NOT_A_COMPLETION_CLAIM]
    for label, entries in (
        ("completed", progress.completed),
        ("failed", progress.failed),
        ("refused", progress.refused),
        ("stale", progress.stale),
    ):
        checklist = _checklist(entries)
        if checklist:
            sections.append(f"{label} {checklist}")

    if progress.last_effective:
        sections.append(f"last effective step {progress.last_effective}")

    pending = _pending_text(progress)
    if pending:
        sections.append(pending)

    return sections[0] + ": " + "; ".join(sections[1:]) + "."


def _checklist(entries: tuple[tuple[str, int], ...]) -> str:
    if not entries:
        return ""

    shown = ", ".join(f"{verb}={count}" for verb, count in entries[:MAXIMUM_LISTED_TYPES])
    hidden = len(entries) - MAXIMUM_LISTED_TYPES
    if hidden > 0:
        return f"{shown}, +{hidden} other types"

    return shown


def _pending_text(progress: _Progress) -> str:
    notes: list[str] = []
    if progress.no_effect_steps:
        noun = "step" if progress.no_effect_steps == 1 else "steps"
        notes.append(f"{progress.no_effect_steps} no-effect {noun}")
    if progress.is_unverified:
        notes.append("result unverified")
    if not notes:
        return ""

    return "pending verification: " + ", ".join(notes)
