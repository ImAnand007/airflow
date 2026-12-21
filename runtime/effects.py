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


@dataclass(frozen=True)
class _Place:
    value: str
    length: int
    start: int | None
    selected: str | None


def insertion_effect(before: TextState, after: TextState, text: str) -> Effect:
    """Classify an insertion against the text state read before the write."""
    if not before.is_readable or not after.is_readable or not text:
        return Effect.UNCERTAIN

    after_value = after.value
    if after_value is None or before.value is None:
        return Effect.UNCERTAIN
    place = _place_of(before)
    if place is None:
        return Effect.UNCHANGED if _is_unchanged(before, after) else Effect.UNCERTAIN
    if after_value == before.value:
        if _is_unchanged(before, after):
            return Effect.UNCHANGED

        return Effect.VERIFIED if _insertion_matches(place, after, text) else Effect.UNCERTAIN
    if _insertion_matches(place, after, text):
        return Effect.VERIFIED
    if _partial_insertion_matches(place, after_value, text):
        return Effect.PARTIAL

    return Effect.UNCERTAIN


def replacement_effect(before: TextState, after: TextState, text: str) -> Effect:
    """Classify a whole-value replacement against the text state read before the write."""
    if not before.is_readable or not after.is_readable:
        return Effect.UNCERTAIN
    after_value = after.value
    if after_value is None:
        return Effect.UNCERTAIN
    if after_value == text:
        if before.value != text:
            return Effect.VERIFIED
        return insertion_effect(before, after, text)
    if after_value == before.value:
        return Effect.UNCHANGED
    if after_value and text.startswith(after_value):
        return Effect.PARTIAL

    return Effect.UNCERTAIN


def _place_of(state: TextState) -> _Place | None:
    value = state.value
    if value is None:
        return None
    if state.selection is not None:
        start, length = state.selection
        if start < 0 or length < 0 or start + length > len(value):
            return None
        if state.selected is not None and state.selected != value[start:start + length]:
            return None
        return _Place(value, length, start, None)
    if state.selected:
        return _Place(value, len(state.selected), None, state.selected)

    return _Place(value, 0, None, None)


def _insertion_matches(place: _Place, after: TextState, inserted: str) -> bool:
    after_value = after.value
    if after_value is None:
        return False
    is_consistent, caret = _after_caret(after)
    if not is_consistent:
        return False

    return _matches(place, after_value, inserted, caret)


def _after_caret(state: TextState) -> tuple[bool, tuple[int, int] | None]:
    value = state.value
    if state.selection is None or value is None:
        return True, None
    start, length = state.selection
    if start < 0 or length < 0 or start + length > len(value):
        return False, None

    return True, (start, length)


def _partial_insertion_matches(place: _Place, after_value: str, text: str) -> bool:
    added = len(after_value) - len(place.value) + place.length
    if added <= 0 or added >= len(text):
        return False

    return _matches(place, after_value, text[:added], None)


def _matches(place: _Place, after_value: str, inserted: str,
             caret: tuple[int, int] | None) -> bool:
    value = place.value
    if len(after_value) != len(value) - place.length + len(inserted):
        return False
    prefix = _common_prefix(value, after_value)
    suffix = _common_suffix(value, after_value)
    lower = max(0, len(value) - place.length - suffix)
    upper = min(prefix, len(value) - place.length)
    if lower > upper:
        return False
    if place.start is not None:
        lower = max(lower, place.start)
        upper = min(upper, place.start)
    if caret is not None:
        position, length = caret
        if length not in (0, len(inserted)):
            return False
        start = position if length else position - len(inserted)
        lower = max(lower, start)
        upper = min(upper, start)
    if lower > upper:
        return False

    start = after_value.find(inserted, lower, upper + len(inserted))
    if start < 0:
        return False
    if place.selected is None or value.startswith(place.selected, start):
        return True

    selected_at = value.find(place.selected, lower, upper + place.length)
    return selected_at >= 0 and after_value.startswith(inserted, selected_at)


def _is_unchanged(before: TextState, after: TextState) -> bool:
    if after.value != before.value:
        return False
    if after.selection is not None and before.selection is not None:
        return before.selection == after.selection
    return after.selected is None or before.selected is None or before.selected == after.selected


def _common_prefix(left: str, right: str) -> int:
    limit = min(len(left), len(right))
    at = 0
    while at < limit and left[at] == right[at]:
        at += 1

    return at


def _common_suffix(left: str, right: str) -> int:
    limit = min(len(left), len(right))
    at = 0
    while at < limit and left[-1 - at] == right[-1 - at]:
        at += 1

    return at
