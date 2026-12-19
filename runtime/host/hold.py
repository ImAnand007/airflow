from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from typing import Protocol

from .. import keys
from . import taps

EventCallback = Callable[[str, int, int, bool], None]
LostCallback = Callable[[], None]
StopLoop = Callable[[], None]
ReadyCallback = Callable[[StopLoop], bool]
CancelledCallback = Callable[[], bool]

RUN_LOOP_STOP_DIAGNOSTIC = "the hold key loop could not be stopped"
_DISABLED_NAMES = ("kCGEventTapDisabledByTimeout", "kCGEventTapDisabledByUserInput")
_STOP_TIMEOUT_IN_SECONDS = 0.1


class HoldBridge(Protocol):
    def run(self, on_event: EventCallback, on_lost: LostCallback,
            on_ready: ReadyCallback, is_cancelled: CancelledCallback) -> None:
        """Install the hold tap and run its loop until stopped or lost."""


def _disabled_types(platform: object) -> frozenset[int]:
    values = (getattr(platform, name, None) for name in _DISABLED_NAMES)
    return frozenset(value for value in values if isinstance(value, int))


class MacHoldBridge:
    def run(self, on_event: EventCallback, on_lost: LostCallback,
            on_ready: ReadyCallback, is_cancelled: CancelledCallback) -> None:
        """Run the hold tap with Quartz loaded lazily."""
        listen(taps.platform(), on_event, on_lost, on_ready, is_cancelled)


class ModuleHoldBridge:
    def __init__(self, platform: object) -> None:
        self._platform = platform

    def run(self, on_event: EventCallback, on_lost: LostCallback,
            on_ready: ReadyCallback, is_cancelled: CancelledCallback) -> None:
        """Run the hold tap against an injected platform module."""
        listen(self._platform, on_event, on_lost, on_ready, is_cancelled)


class _RunLoopGate:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._finished = threading.Event()
        self._is_requested = False
        self._is_running = False
        self._owner: int | None = None

    def begin(self) -> bool:
        with self._lock:
            self._owner = threading.get_ident()
            if self._is_requested:
                return False
            self._is_running = True
            return True

    def is_stop_requested(self) -> bool:
        with self._lock:
            return self._is_requested

    def finish(self) -> None:
        with self._lock:
            self._is_running = False
        self._finished.set()

    def request_stop(self, platform: object, loop: object) -> None:
        with self._lock:
            self._is_requested = True
            is_running = self._is_running
            owner = self._owner

        if not is_running:
            return
        if owner == threading.get_ident():
            self._call_run_loop_stop(platform, loop)
            return

        if not self._schedule_run_loop_stop(platform, loop):
            self._call_run_loop_stop(platform, loop)

        self._finished.wait(_STOP_TIMEOUT_IN_SECONDS)

    def _schedule_run_loop_stop(self, platform: object, loop: object) -> bool:
        perform_block = getattr(platform, "CFRunLoopPerformBlock", None)
        wake_up = getattr(platform, "CFRunLoopWakeUp", None)
        if not callable(perform_block) or not callable(wake_up):
            return False

        try:
            perform_block(loop, platform.kCFRunLoopCommonModes,
                          lambda: self._call_run_loop_stop(platform, loop))
            wake_up(loop)
        except Exception:  # noqa: BLE001  a failed platform call must not block shutdown
            return False

        return True

    def _call_run_loop_stop(self, platform: object, loop: object) -> None:
        try:
            platform.CFRunLoopStop(loop)
        except Exception as error:  # noqa: BLE001  a failed platform call must not block shutdown
            _report_run_loop_stop_failure(error)


def _report_run_loop_stop_failure(error: BaseException) -> None:
    try:
        print(f"warning: {RUN_LOOP_STOP_DIAGNOSTIC}: {type(error).__name__}",
              file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001  a diagnostic must not block shutdown
        return


def listen(platform: object, on_event: EventCallback, on_lost: LostCallback,
           on_ready: ReadyCallback, is_cancelled: CancelledCallback) -> None:
    """Run a verified listen-only hold tap on this thread's run loop."""
    if is_cancelled():
        return

    disabled = _disabled_types(platform)
    loop = platform.CFRunLoopGetCurrent()
    gate = _RunLoopGate()

    def stop() -> None:
        gate.request_stop(platform, loop)

    lost = False

    def tap_lost() -> None:
        nonlocal lost
        if lost:
            return
        lost = True
        on_lost()

    def callback(proxy: object, kind: int, event: object, refcon: object) -> object:
        if kind in disabled:
            tap_lost()
            return event

        keycode = int(platform.CGEventGetIntegerValueField(event, platform.kCGKeyboardEventKeycode))
        flags = int(platform.CGEventGetFlags(event))
        ours = keys.is_ours(event)
        if kind == platform.kCGEventFlagsChanged:
            on_event("flags", keycode, flags, ours)
        elif kind == platform.kCGEventKeyDown:
            on_event("down", keycode, flags, ours)
        elif kind == platform.kCGEventKeyUp:
            on_event("up", keycode, flags, ours)
        return event

    mask = (platform.CGEventMaskBit(platform.kCGEventFlagsChanged)
            | platform.CGEventMaskBit(platform.kCGEventKeyDown)
            | platform.CGEventMaskBit(platform.kCGEventKeyUp))
    tap = platform.CGEventTapCreate(platform.kCGSessionEventTap, platform.kCGHeadInsertEventTap,
                                    platform.kCGEventTapOptionListenOnly, mask, callback, None)
    if tap is None or is_cancelled():
        return

    def enable() -> bool:
        platform.CGEventTapEnable(tap, True)
        return bool(platform.CGEventTapIsEnabled(tap))

    def ready() -> bool:
        if is_cancelled() or not enable():
            return False

        if is_cancelled() or not on_ready(stop):
            return False

        return not is_cancelled()

    ran = False
    try:
        source = platform.CFMachPortCreateRunLoopSource(None, tap, 0)
        if source is None:
            return

        platform.CFRunLoopAddSource(loop, source, platform.kCFRunLoopCommonModes)
        if not ready() or not gate.begin():
            return

        try:
            if gate.is_stop_requested():
                return

            ran = True
            platform.CFRunLoopRun()
        finally:
            gate.finish()
    finally:
        if ran and not lost and not is_cancelled():
            on_lost()
