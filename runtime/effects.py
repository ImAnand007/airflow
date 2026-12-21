from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Effect(StrEnum):
    VERIFIED = "verified"
    PARTIAL = "partial"
    UNCHANGED = "unchanged"
    UNCERTAIN = "uncertain"
    REJECTED = "rejected"
    STOPPED = "stopped"


@dataclass(frozen=True)
class TextState:
    value: str | None = None
    selected: str | None = None
    selection: tuple[int, int] | None = None
    is_stale: bool = False

    @property
    def is_readable(self) -> bool:
        """Whether the state carries a present text value to compare against."""
        return self.value is not None and not self.is_stale


def insertion_effect(before: TextState, after: TextState, text: str) -> Effect:
    """Classify an insertion against the text state read before the write."""
    if not before.is_readable or not after.is_readable or not text:
        return Effect.UNCERTAIN

    expected = inserted_values(before, text)
    if not expected:
        return Effect.UNCHANGED if after.value == before.value else Effect.UNCERTAIN
    if after.value in expected:
        return Effect.VERIFIED
    if after.value == before.value:
        return Effect.UNCHANGED
    if _is_partial_insertion(before, after.value or "", text):
        return Effect.PARTIAL

    return Effect.UNCERTAIN


def replacement_effect(before: TextState, after: TextState, text: str) -> Effect:
    """Classify a whole-value replacement against the text state read before the write."""
    if not before.is_readable or not after.is_readable:
        return Effect.UNCERTAIN
    if after.value == text:
        return Effect.VERIFIED
    if after.value == before.value:
        return Effect.UNCHANGED
    if after.value and text.startswith(after.value):
        return Effect.PARTIAL

    return Effect.UNCERTAIN


def inserted_values(before: TextState, text: str) -> set[str]:
    """The whole values that inserting text at the selection or caret can produce."""
    value = before.value
    if value is None:
        return set()

    spans = replacement_spans(before)
    if spans is None:
        return {value[:index] + text + value[index:] for index in range(len(value) + 1)}

    return {value[:start] + text + value[end:] for start, end in spans}


def replacement_spans(state: TextState) -> list[tuple[int, int]] | None:
    """The selected spans in the value, or None when the place is unknown."""
    value = state.value
    if value is None:
        return []

    if state.selection is not None:
        start, length = state.selection
        if not (0 <= start <= len(value) and 0 <= length <= len(value) - start):
            return []
        selected = value[start:start + length]
        if state.selected is not None and state.selected != selected:
            return []

        return [(start, start + length)]

    if not state.selected:
        return None

    return [(at, at + len(state.selected)) for at in _occurrences(value, state.selected)]


def _occurrences(value: str, selected: str) -> list[int]:
    starts: list[int] = []
    at = value.find(selected)
    while at >= 0:
        starts.append(at)
        at = value.find(selected, at + 1)

    return starts


def _is_partial_insertion(before: TextState, after: str, text: str) -> bool:
    if before.value is None or not after:
        return False

    for length in range(1, len(text)):
        if after in inserted_values(before, text[:length]):
            return True

    return False
