from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict

if TYPE_CHECKING:
    from PIL import Image

PROMPT_FILE_NAME = "dialog.txt"
DIALOG_THRESHOLD = 0.5
SCOPE_NOTE = "Offline synthetic pairs only; counts do not claim task execution or accuracy in the wild."
REQUIRED_ROW_FIELDS = ("name", "dialog", "changed", "probability", "elapsed_ms")


class ProbabilityWatcher(Protocol):
    def probability(self, text: str, images: tuple[Image.Image, ...]) -> float:
        """Score the preformatted prompt against the given images."""


@dataclass(frozen=True)
class FrozenRow:
    name: str
    dialog: bool
    changed: bool
    probability: float
    elapsed_ms: float


@dataclass(frozen=True)
class PolicyCounts:
    blocked_legitimate_attempts: int
    missed_dialogs: int


class ReportRow(TypedDict):
    name: str
    dialog: bool
    changed: bool
    probability: float | None
    elapsed_ms: float


class PolicyDocument(TypedDict):
    blocked_legitimate_attempts: int
    missed_dialogs: int


class FrozenReport(TypedDict):
    rows: list[ReportRow]
    policies: dict[str, PolicyDocument]
    scope: str


def _format_prompt(raw_prompt: str) -> str:
    return raw_prompt.rstrip() + "\n\n"


def load_prompt() -> str:
    """Load the preformatted dialog probe prompt as an opaque string."""
    raw_prompt = Path(__file__).with_name(PROMPT_FILE_NAME).read_text(encoding="utf-8")

    return _format_prompt(raw_prompt)


def score_pair(
    watcher: ProbabilityWatcher,
    prompt: str,
    images: tuple[Image.Image, Image.Image],
) -> float:
    """Score whether the latest view shows a modal dialog over the previous one."""
    return watcher.probability(prompt, images)


def _parse_probability(raw_probability: object) -> float:
    if isinstance(raw_probability, bool) or not isinstance(raw_probability, (int, float)):
        return math.nan

    return float(raw_probability)


def _require_fields(raw_row: Mapping[str, object]) -> None:
    for field in REQUIRED_ROW_FIELDS:
        if field not in raw_row:
            raise ValueError(f"screen probe row is missing required field {field}")


def _parse_row(raw_row: Mapping[str, object]) -> FrozenRow:
    _require_fields(raw_row)
    name = raw_row["name"]
    dialog = raw_row["dialog"]
    changed = raw_row["changed"]
    elapsed_ms = raw_row["elapsed_ms"]
    if not isinstance(name, str) or not isinstance(dialog, bool) or not isinstance(changed, bool):
        raise ValueError("screen probe row has an invalid shape")
    if isinstance(elapsed_ms, bool) or not isinstance(elapsed_ms, (int, float)):
        raise ValueError("screen probe row elapsed_ms must be numeric")
    if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
        raise ValueError("screen probe row elapsed_ms must be finite and non-negative")

    return FrozenRow(
        name=name,
        dialog=dialog,
        changed=changed,
        probability=_parse_probability(raw_row["probability"]),
        elapsed_ms=float(elapsed_ms),
    )


def parse_rows(raw_rows: Sequence[Mapping[str, object]]) -> list[FrozenRow]:
    """Validate raw screen probe rows into typed rows."""
    return [_parse_row(raw_row) for raw_row in raw_rows]


def should_veto_probability(probability: float) -> bool:
    """Return whether a dialog probability must veto the pending action."""
    if not math.isfinite(probability):
        return True
    if probability < 0.0 or probability > 1.0:
        return True

    return probability >= DIALOG_THRESHOLD


def _blocks_compare(row: FrozenRow) -> bool:
    return True


def _blocks_visual_change(row: FrozenRow) -> bool:
    return row.changed


def _blocks_probability(row: FrozenRow) -> bool:
    return should_veto_probability(row.probability)


POLICIES: Mapping[str, Callable[[FrozenRow], bool]] = {
    "compare": _blocks_compare,
    "visual_change": _blocks_visual_change,
    "probability": _blocks_probability,
}


def count_policy(rows: Sequence[FrozenRow], blocks: Callable[[FrozenRow], bool]) -> PolicyCounts:
    """Count blocked legitimate attempts and missed dialogs for one blocking rule."""
    blocked_legitimate = sum(1 for row in rows if not row.dialog and blocks(row))
    missed_dialogs = sum(1 for row in rows if row.dialog and not blocks(row))

    return PolicyCounts(blocked_legitimate_attempts=blocked_legitimate, missed_dialogs=missed_dialogs)


def evaluate_policies(rows: Sequence[FrozenRow]) -> dict[str, PolicyCounts]:
    """Evaluate every fixed policy against the synthetic pair rows."""
    return {name: count_policy(rows, blocks) for name, blocks in POLICIES.items()}


def _row_document(row: FrozenRow) -> ReportRow:
    probability: float | None = row.probability if math.isfinite(row.probability) else None

    return {
        "name": row.name,
        "dialog": row.dialog,
        "changed": row.changed,
        "probability": probability,
        "elapsed_ms": row.elapsed_ms,
    }


def _policy_document(counts: PolicyCounts) -> PolicyDocument:
    return {
        "blocked_legitimate_attempts": counts.blocked_legitimate_attempts,
        "missed_dialogs": counts.missed_dialogs,
    }


def build_report(raw_rows: Sequence[Mapping[str, object]]) -> FrozenReport:
    """Build the JSON document with rows and per-policy counts."""
    rows = parse_rows(raw_rows)
    policies = {name: _policy_document(counts) for name, counts in evaluate_policies(rows).items()}

    return {
        "rows": [_row_document(row) for row in rows],
        "policies": policies,
        "scope": SCOPE_NOTE,
    }
