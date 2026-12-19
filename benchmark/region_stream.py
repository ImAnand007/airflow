from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from benchmark.regions.geometry import Band, BoxedLabel

DEFAULT_MAX_WINDOWS = 16
DEFAULT_MAX_LABELS_PER_WINDOW = 256
CHANGE_ADDED = "added"
CHANGE_REMOVED = "removed"
CHANGE_MOVED = "moved"


@dataclass(frozen=True)
class WindowContext:
    window_id: str
    document_id: str
    scale: int
    width_in_points: float
    height_in_points: float
    is_private: bool = False


@dataclass(frozen=True)
class RegionObservation:
    context: WindowContext
    sequence: int
    labels: Sequence[BoxedLabel]
    region: Band | None = None


@dataclass(frozen=True)
class LabelChange:
    kind: str
    label: BoxedLabel
    previous: BoxedLabel | None = None


@dataclass(frozen=True)
class StreamUpdate:
    labels: tuple[BoxedLabel, ...]
    changes: tuple[LabelChange, ...]
    is_invalidated: bool
    is_stale: bool


@dataclass(frozen=True)
class _WindowState:
    context: WindowContext
    sequence: int
    labels: tuple[BoxedLabel, ...]


class RegionStream:
    def __init__(
        self,
        max_windows: int = DEFAULT_MAX_WINDOWS,
        max_labels_per_window: int = DEFAULT_MAX_LABELS_PER_WINDOW,
    ) -> None:
        """Create an empty stream with bounded window and label retention."""
        if max_windows < 1:
            raise ValueError("max_windows must be at least one")
        if max_labels_per_window < 1:
            raise ValueError("max_labels_per_window must be at least one")

        self._max_windows = max_windows
        self._max_labels_per_window = max_labels_per_window
        self._windows: OrderedDict[str, _WindowState] = OrderedDict()
        self._active_window_id: str | None = None

    @property
    def visible_labels(self) -> tuple[BoxedLabel, ...]:
        """Return the labels currently visible for the active window."""
        if self._active_window_id is None:
            return ()

        state = self._windows.get(self._active_window_id)
        if state is None:
            return ()

        return state.labels

    @property
    def tracked_window_count(self) -> int:
        """Return how many window states are currently retained."""
        return len(self._windows)

    def labels_for(self, window_id: str) -> tuple[BoxedLabel, ...]:
        """Return retained labels for one window, or empty when it is untracked."""
        state = self._windows.get(window_id)
        if state is None:
            return ()

        return state.labels

    def apply(self, observation: RegionObservation) -> StreamUpdate:
        """Apply one region OCR observation and return the resulting visible state."""
        _validate_observation(observation)
        window_id = observation.context.window_id
        state = self._windows.get(window_id)

        if state is not None and observation.sequence <= state.sequence:
            return StreamUpdate(self.visible_labels, (), False, True)

        return self._apply_accepted(observation, state)

    def _apply_accepted(self, observation: RegionObservation, state: _WindowState | None) -> StreamUpdate:
        window_id = observation.context.window_id
        is_switch = self._active_window_id is not None and self._active_window_id != window_id
        is_invalidated = is_switch or (state is not None and state.context != observation.context)
        previous = self.visible_labels if is_switch else (state.labels if state is not None else ())
        base_labels = () if is_invalidated else (state.labels if state is not None else ())
        labels = self._next_labels(observation, base_labels)

        if is_switch:
            self._clear_active_labels()

        changes = _invalidated_changes(previous, labels) if is_invalidated else _diff_labels(previous, labels)
        self._active_window_id = window_id
        self._store(observation.context, observation.sequence, labels)

        return StreamUpdate(labels, changes, is_invalidated, False)

    def _next_labels(
        self,
        observation: RegionObservation,
        base_labels: tuple[BoxedLabel, ...],
    ) -> tuple[BoxedLabel, ...]:
        if observation.context.is_private:
            return ()

        incoming = tuple(observation.labels)
        if observation.region is None:
            kept: tuple[BoxedLabel, ...] = ()
        else:
            kept = tuple(label for label in base_labels if not observation.region.contains(label))

        if len(kept) + len(incoming) <= self._max_labels_per_window:
            return kept + incoming

        remaining_capacity = max(0, self._max_labels_per_window - len(incoming))
        return kept[:remaining_capacity] + incoming[: self._max_labels_per_window]

    def _clear_active_labels(self) -> None:
        if self._active_window_id is None:
            return

        active_state = self._windows.get(self._active_window_id)
        if active_state is not None:
            self._windows[self._active_window_id] = replace(active_state, labels=())

    def _store(self, context: WindowContext, sequence: int, labels: tuple[BoxedLabel, ...]) -> None:
        self._windows[context.window_id] = _WindowState(context, sequence, labels)
        self._windows.move_to_end(context.window_id)

        while len(self._windows) > self._max_windows:
            self._windows.popitem(last=False)


def _validate_observation(observation: RegionObservation) -> None:
    context = observation.context
    if observation.sequence < 0:
        raise ValueError("sequence must not be negative")
    if not context.window_id:
        raise ValueError("window_id must not be empty")
    if context.scale < 1:
        raise ValueError("scale must be at least one")
    if context.width_in_points <= 0 or context.height_in_points <= 0:
        raise ValueError("window size must be positive")


def _invalidated_changes(
    previous: tuple[BoxedLabel, ...],
    current: tuple[BoxedLabel, ...],
) -> tuple[LabelChange, ...]:
    removed = [LabelChange(CHANGE_REMOVED, label) for label in previous]
    added = [LabelChange(CHANGE_ADDED, label) for label in current]

    return tuple(removed + added)


def _diff_labels(
    previous: tuple[BoxedLabel, ...],
    current: tuple[BoxedLabel, ...],
) -> tuple[LabelChange, ...]:
    unmatched_previous, unmatched_current = _without_identical(previous, current)
    moves, removed, added = _match_moves(unmatched_previous, unmatched_current)
    changes = list(moves)
    changes.extend(LabelChange(CHANGE_REMOVED, label) for label in removed)
    changes.extend(LabelChange(CHANGE_ADDED, label) for label in added)

    return tuple(changes)


def _without_identical(
    previous: tuple[BoxedLabel, ...],
    current: tuple[BoxedLabel, ...],
) -> tuple[tuple[BoxedLabel, ...], tuple[BoxedLabel, ...]]:
    remaining = list(current)
    unmatched_previous = []
    for label in previous:
        if label in remaining:
            remaining.remove(label)
        else:
            unmatched_previous.append(label)

    return tuple(unmatched_previous), tuple(remaining)


def _match_moves(
    previous: tuple[BoxedLabel, ...],
    current: tuple[BoxedLabel, ...],
) -> tuple[tuple[LabelChange, ...], tuple[BoxedLabel, ...], tuple[BoxedLabel, ...]]:
    remaining = list(current)
    moves = []
    removed = []
    for old_label in previous:
        same_text = [label for label in remaining if label.text == old_label.text]
        if not same_text:
            removed.append(old_label)
            continue

        closest = _closest_label(old_label, same_text)
        remaining.remove(closest)
        moves.append(LabelChange(CHANGE_MOVED, closest, old_label))

    return tuple(moves), tuple(removed), tuple(remaining)


def _closest_label(reference: BoxedLabel, candidates: Sequence[BoxedLabel]) -> BoxedLabel:
    center = _center_of(reference)

    return min(candidates, key=lambda label: math.dist(center, _center_of(label)))


def _center_of(label: BoxedLabel) -> tuple[float, float]:
    left, top, width, height = label.frame

    return left + width / 2, top + height / 2
