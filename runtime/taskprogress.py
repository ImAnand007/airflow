from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .actiontiming import is_effective_action
from .actions import VERBS, ParseError, parse_line
from .progress.tracker import UNVERIFIED
from .result import DONE, FAILED, REFUSED, STALE
from .session_types import Report

MINIMUM_RECEIPTS = 2
MAXIMUM_LISTED_TYPES = 4
TRACKED_STATUSES = frozenset((DONE, FAILED, REFUSED, STALE))
STATUS_SECTIONS = ((DONE, "completed"), (FAILED, "failed"), (REFUSED, "refused"), (STALE, "stale"))
NOT_A_COMPLETION_CLAIM = "Task receipts (not proof of completion)"


@dataclass(frozen=True)
class _Receipt:
    verb: str
    status: str
    source: str | None


def prompt_line(report: Report) -> str:
    """Return one bounded progress line from executor receipts, or "" for short or no progress.

    Args:
        report: A task report whose actions hold typed line and status receipts.

    Returns:
        One deterministic prompt line without action arguments, or an empty string.
    """
    receipts = _receipts(report.actions)
    if len(receipts) < MINIMUM_RECEIPTS:
        return ""

    return _render(receipts, report)


def _receipts(actions: Sequence[object]) -> list[_Receipt]:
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

    try:
        action = parse_line(line)
    except ParseError:
        return None
    if action is None or action.verb not in VERBS:
        return None

    source = entry.get("source")

    return _Receipt(verb=action.verb, status=status, source=source if isinstance(source, str) else None)


def _render(receipts: Sequence[_Receipt], report: Report) -> str:
    counts = {status: Counter() for status in TRACKED_STATUSES}
    last_effective = ""
    for receipt in receipts:
        counts[receipt.status][receipt.verb] += 1
        if is_effective_action(receipt.status, receipt.verb, receipt.source):
            last_effective = receipt.verb

    sections = [NOT_A_COMPLETION_CLAIM]
    for status, label in STATUS_SECTIONS:
        ordered = sorted(counts[status].items(), key=lambda pair: (-pair[1], pair[0]))
        checklist = _checklist(tuple(ordered))
        if checklist:
            sections.append(f"{label} {checklist}")

    if last_effective:
        sections.append(f"last effective step {last_effective}")

    pending = _pending_text(report)
    if pending:
        sections.append(pending)

    return sections[0] + ": " + "; ".join(sections[1:]) + "."


def _checklist(entries: tuple[tuple[str, int], ...]) -> str:
    shown = ", ".join(f"{verb}={count}" for verb, count in entries[:MAXIMUM_LISTED_TYPES])
    hidden = len(entries) - MAXIMUM_LISTED_TYPES

    return f"{shown}, +{hidden} other types" if hidden > 0 else shown


def _pending_text(report: Report) -> str:
    notes: list[str] = []
    if report.no_effect_steps > 0:
        noun = "step" if report.no_effect_steps == 1 else "steps"
        notes.append(f"{report.no_effect_steps} no-effect {noun}")
    if report.error == UNVERIFIED:
        notes.append("result unverified")
    if not notes:
        return ""

    return "pending verification: " + ", ".join(notes)
