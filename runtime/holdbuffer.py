from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from typing import Protocol

from .audio import capture_time, unstamped
from .heldmic import capture_ownership, capture_press
from .holdstate import HoldPress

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
        self._held_back: deque[HeardChunk] = deque()
        self._has_ended = False
        self._was_stopped = False
        self._failure: BaseException | None = None

    def heard_in_order(self) -> Iterator[HeardChunk]:
        """Yield each chunk in read order: held chunks first, then the source."""
        while True:
            while self._held_back:
                yield self._held_back.popleft()

            if self._failure is not None:
                failure, self._failure = self._failure, None
                raise failure

            if self._has_ended:
                return

            try:
                raw = next(self._chunks)
            except StopIteration:
                return

            yield self._read(raw)

    def observe_stop(self, stop_flag: StopSetting) -> None:
        """Discard buffered chunks when the stop flag becomes set."""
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

        self._track_stop(stop_flag)
        heard = self._read(raw)
        if stop_listener.hear(heard[1], heard[2]):
            self._track_stop(stop_flag)
            return True

        if self._track_stop(stop_flag):
            return True

        self._held_back.append(heard)
        return True

    def _track_stop(self, stop_flag: StopSetting) -> bool:
        is_stopped = stop_flag.is_set()
        has_just_stopped = is_stopped and not self._was_stopped
        if has_just_stopped:
            self._held_back.clear()
        self._was_stopped = is_stopped
        return has_just_stopped

    def _read(self, raw: object) -> HeardChunk:
        ownership = capture_ownership(raw) if self._is_hold else None
        if ownership is None:
            is_open = self._is_key_open() if self._is_hold else None
            return capture_time(raw), unstamped(raw), is_open, None, None

        epoch, is_held = ownership
        press = capture_press(raw) if self._is_hold else None
        return capture_time(raw), unstamped(raw), is_held, epoch, press
