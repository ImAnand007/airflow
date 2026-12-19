from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from benchmark.background.schema import AppSighting, Point, Reading, WindowSighting

# The window server's own filter for "an ordinary window", as runtime/axtree.py reads the front
# app by windows: layer 0, visible, and larger than a tooltip or a badge.
ORDINARY_WINDOW_LAYER = 0
MINIMUM_WINDOW_WIDTH_IN_POINTS = 80
MINIMUM_WINDOW_HEIGHT_IN_POINTS = 60
AX_MESSAGE_TIMEOUT_IN_SECONDS = 1.0
ACTIVATED_SELECTOR = "applicationActivated:"


class Initializable(Protocol):
    def init(self) -> object:
        """Finish initialization in the base object's implementation."""


class ObjectiveCModule(Protocol):
    def super(self, class_: type, instance: object) -> Initializable:
        """Start the base implementation's call for an instance."""


class ObserverRuntime(Protocol):
    objective_c: ObjectiveCModule
    base_class: type


@dataclass(frozen=True)
class _PyObjCObserverRuntime:
    objective_c: ObjectiveCModule
    base_class: type


class MacProbe:
    def __init__(self) -> None:
        from vendor.opendive.mac.ax import AXBackend

        self._ax = AXBackend(message_timeout=AX_MESSAGE_TIMEOUT_IN_SECONDS)
        self._observer: object | None = None

    def read(self) -> Reading:
        """The front app and its focused window (Accessibility), the key window (the window server) and the pointer."""
        front = self._front_app()
        focused = self._focused_window(front.pid) if front is not None else None
        return Reading(front, focused, _key_window(), _pointer())

    def listen_for_activations(self, on_activation: Callable[[AppSighting], None]) -> bool:
        """Hear every app the workspace activates, delivered by the main thread's run loop."""
        from AppKit import NSWorkspace, NSWorkspaceDidActivateApplicationNotification

        self._observer = _observer_class().alloc().initWithCallback_(
            lambda notification: on_activation(_activated_app(notification)))
        center = NSWorkspace.sharedWorkspace().notificationCenter()
        center.addObserver_selector_name_object_(self._observer, ACTIVATED_SELECTOR,
                                                 NSWorkspaceDidActivateApplicationNotification, None)
        return True

    def stop_listening(self) -> None:
        """Stop hearing activations."""
        if self._observer is None:
            return

        from AppKit import NSWorkspace

        NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self._observer)
        self._observer = None

    def _front_app(self) -> AppSighting | None:
        element = self._ax.attr_raw(self._ax.systemwide, "AXFocusedApplication")
        pid = self._ax.pid_of(element) if element is not None else None
        if not pid:
            return None
        return AppSighting(int(pid), _bundle_id(int(pid)))

    def _focused_window(self, pid: int) -> WindowSighting | None:
        window = self._ax.attr_raw(self._ax.app_element(pid), "AXFocusedWindow")
        if window is None:
            return None

        number = self._ax.attr(window, "AXWindowNumber")
        title = self._ax.attr(window, "AXTitle")
        return WindowSighting(pid, number if isinstance(number, int) else None, str(title or ""))


def _bundle_id(pid: int) -> str:
    from AppKit import NSRunningApplication

    application = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if application is None:
        return ""
    return str(application.bundleIdentifier() or "")


def _key_window() -> WindowSighting | None:
    import Quartz

    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    windows = Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []
    own_pid = os.getpid()
    for window in windows:
        if _is_ordinary_window(window, own_pid):
            return WindowSighting(int(window["kCGWindowOwnerPID"]), int(window["kCGWindowNumber"]),
                                  str(window.get("kCGWindowName") or ""))
    return None


def _is_ordinary_window(window: dict, own_pid: int) -> bool:
    bounds = window.get("kCGWindowBounds") or {}
    return (window.get("kCGWindowLayer") == ORDINARY_WINDOW_LAYER and window.get("kCGWindowOwnerPID") != own_pid
            and (window.get("kCGWindowAlpha") or 0) > 0
            and (bounds.get("Width") or 0) >= MINIMUM_WINDOW_WIDTH_IN_POINTS
            and (bounds.get("Height") or 0) >= MINIMUM_WINDOW_HEIGHT_IN_POINTS)


def _pointer() -> Point | None:
    import Quartz

    event = Quartz.CGEventCreate(None)
    if event is None:
        return None
    location = Quartz.CGEventGetLocation(event)
    return float(location.x), float(location.y)


def _activated_app(notification: object) -> AppSighting:
    from AppKit import NSWorkspaceApplicationKey

    application = notification.userInfo()[NSWorkspaceApplicationKey]
    return AppSighting(int(application.processIdentifier()), str(application.bundleIdentifier() or ""))


@lru_cache(maxsize=1)
def _observer_class(runtime: ObserverRuntime | None = None) -> type:
    if runtime is None:
        runtime = _load_observer_runtime()
    return _define_observer_class(runtime)


def _load_observer_runtime() -> ObserverRuntime:
    import objc
    from Foundation import NSObject

    return _PyObjCObserverRuntime(objc, NSObject)


def _define_observer_class(runtime: ObserverRuntime) -> type:
    class FreefallWitnessActivationObserver(runtime.base_class):
        def initWithCallback_(self, callback: Callable[[object], None]) -> object:
            self = runtime.objective_c.super(FreefallWitnessActivationObserver, self).init()
            if self is None:
                return None
            self.callback = callback
            return self

        def applicationActivated_(self, notification: object) -> None:
            self.callback(notification)

    return FreefallWitnessActivationObserver
