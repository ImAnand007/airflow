from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from typing import Protocol

from .audio import MAX_QUEUED_CHUNKS, capture_time, unstamped
from .audio_stop import StopMark, StopTracker, capture_stop
from .heldmic import capture_ownership, capture_press
from .holdstate import HoldPress
from .replay_gap import ReplayGap

HeardChunk = tuple[float | None, object, bool | None, int | None, HoldPress | None]


class StopHearing(Protocol):
    def hear(self, chunk: object, is_key_open: bool | None) -> bool: ...


class StopSetting(Protocol):
    def set(self) -> None: ...

    def is_set(self) -> bool: ...


class HoldBuffer:
    def __init__(self, source: Iterable[object], is_hold: bool, is_key_open: Callable[[], bool]) -> None:
        self._chunks = iter(source)
        self._is_hold = is_hold
        self._is_key_open = is_key_open
        self._held_back: deque[tuple[HeardChunk, StopMark]] = deque()
        self._has_ended = False
        self._stop_tracker = StopTracker()
        self._last_stop_mark: StopMark | None = None
        self._failure: BaseException | None = None
        self._gap_recovery: ReplayGap | None = None
        self._is_press_heard_for_stop = False

    @property
    def current_stop_mark(self) -> StopMark | None:
        """Stop mark captured when the chunk last yielded by `heard_in_order` was read."""
        return self._last_stop_mark

    def heard_in_order(self) -> Iterator[HeardChunk]:
        """Yield each chunk in read order: held chunks first, then the source."""
        while True:
            while self._held_back:
                heard, self._last_stop_mark = self._held_back.popleft()
                yield heard

            if self._failure is not None:
                failure, self._failure = self._failure, None
                raise failure

            if self._has_ended:
                return

            try:
                raw = next(self._chunks)
            except StopIteration:
                return

            self._last_stop_mark = None
            heard = self._read(raw)
            if self._discard_for_gap(heard):
                continue

            yield heard

    def observe_stop(self, stop_flag: StopSetting) -> None:
        """Discard buffered chunks when the stop flag changes."""
        self._track_stop(stop_flag)

    def read_during_command(self, stop_listener: StopHearing, stop_flag: StopSetting) -> bool:
        """Read one chunk while a command runs; return whether reading may continue."""
        self._track_stop(stop_flag)
        try:
            raw = next(self._chunks)
        except StopIteration:
            self._track_stop(stop_flag)
            self._has_ended = True
            return False
        except BaseException as failure:  # noqa: BLE001  raised once the command has ended, where it was read
            self._failure = failure
            if not isinstance(failure, Exception):
                stop_flag.set()
            self._track_stop(stop_flag)
            return False

        mark = capture_stop(stop_flag)
        self._track_stop(stop_flag)
        heard = self._read(raw)
        is_heard_for_stop = stop_listener.hear(heard[1], heard[2])
        has_just_stopped = self._track_stop(stop_flag)
        is_kept = self._keep_unfinished_press(heard, is_heard_for_stop)
        if has_just_stopped or not is_kept:
            self._update_gap_recovery(heard)
            return True

        if self._gap_recovery is not None:
            self._update_gap_recovery(heard)
            return True

        if len(self._held_back) >= MAX_QUEUED_CHUNKS:
            self._handle_overflow(heard, mark)
            return True

        self._held_back.append((heard, mark))
        return True

    def _keep_unfinished_press(self, heard: HeardChunk, is_heard_for_stop: bool) -> bool:
        """Whether to buffer a chunk: a press heard for a stop is kept until it ends, so one that
        outlives the long phase is heard whole instead of from its middle."""
        is_held = self._is_hold and bool(heard[2])
        if not is_heard_for_stop:
            self._is_press_heard_for_stop = self._is_press_heard_for_stop and is_held
            return True

        if self._is_press_heard_for_stop and not is_held:
            self._drop_last_press()

        self._is_press_heard_for_stop = is_held
        return is_held

    def _drop_last_press(self) -> None:
        while self._held_back and self._held_back[-1][0][2]:
            self._held_back.pop()

    def _discard_for_gap(self, heard: HeardChunk) -> bool:
        if self._gap_recovery is None:
            return False

        self._update_gap_recovery(heard)
        return True

    def _update_gap_recovery(self, heard: HeardChunk) -> None:
        if self._gap_recovery is None:
            return

        if self._gap_recovery.is_safe_boundary(heard[1], heard[2]):
            self._gap_recovery = None

    def _handle_overflow(self, heard: HeardChunk, mark: StopMark) -> None:
        fresh, detector, has_boundary = self._split_after_last_boundary()
        if detector.is_safe_boundary(heard[1], heard[2]):
            self._held_back.clear()
            return

        if has_boundary:
            fresh.append((heard, mark))
            self._held_back = deque(fresh[-MAX_QUEUED_CHUNKS:])
            return

        self._held_back.clear()
        self._gap_recovery = detector

    def _split_after_last_boundary(self) -> tuple[list[tuple[HeardChunk, StopMark]], ReplayGap, bool]:
        detector = ReplayGap(self._is_hold)
        fresh: list[tuple[HeardChunk, StopMark]] = []
        has_boundary = False
        for buffered in self._held_back:
            detector, is_boundary = self._scan_buffered(buffered, detector, fresh)
            has_boundary = has_boundary or is_boundary

        return fresh, detector, has_boundary

    def _scan_buffered(
        self,
        buffered: tuple[HeardChunk, StopMark],
        detector: ReplayGap,
        fresh: list[tuple[HeardChunk, StopMark]],
    ) -> tuple[ReplayGap, bool]:
        heard, mark = buffered
        if not detector.is_safe_boundary(heard[1], heard[2]):
            fresh.append((heard, mark))
            return detector, False

        fresh.clear()
        return ReplayGap(self._is_hold), True

    def _track_stop(self, stop_flag: StopSetting) -> bool:
        has_just_stopped = self._stop_tracker.observe(stop_flag)
        if has_just_stopped:
            self._held_back.clear()
        return has_just_stopped

    def _read(self, raw: object) -> HeardChunk:
        ownership = capture_ownership(raw) if self._is_hold else None
        if ownership is None:
            is_open = self._is_key_open() if self._is_hold else None
            return capture_time(raw), unstamped(raw), is_open, None, None

        epoch, is_held = ownership
        press = capture_press(raw) if self._is_hold else None
        return capture_time(raw), unstamped(raw), is_held, epoch, press
