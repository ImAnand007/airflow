from __future__ import annotations

from collections.abc import Callable

import tests.support.axfakes as F
from runtime.desktopstate import NotificationMetadata, ObservedNotification

WINDOW = "Notes"
PID = F.APP["pid"]


def page_nodes() -> dict[str, dict]:
    nodes: dict[str, dict] = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": "menubar"},
        "window": {"AXRole": "AXWindow", "AXTitle": WINDOW, "AXFrame": [0, 0, 600, 400],
                   "AXChildren": ["go", "cancel", "help", "one", "two", "three"]},
        "menubar": {"AXRole": "AXMenuBar", "AXChildren": []},
    }
    for name, title in (("go", "Go"), ("cancel", "Cancel"), ("help", "Help"),
                        ("one", "One"), ("two", "Two"), ("three", "Three")):
        nodes[name] = {"AXRole": "AXButton", "AXTitle": title, "AXFrame": [20, 20, 80, 30]}
    return nodes


class Stream:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.heard = 1
        self.last_at = 0.0
        self.listeners: list[Callable[[ObservedNotification], None]] = []

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        self.listeners.clear()

    def on_notification(self, listener: Callable[[ObservedNotification], None]) -> None:
        self.listeners.append(listener)

    def emit(self, name: str, metadata: NotificationMetadata | None = None) -> None:
        self.heard += 1
        self.last_at += 0.001
        observed = ObservedNotification(self.pid, name, self.last_at, metadata or NotificationMetadata())
        for listener in tuple(self.listeners):
            listener(observed)


class Streams:
    def __init__(self) -> None:
        self.made: list[Stream] = []

    def __call__(self, pid: int) -> Stream:
        stream = Stream(pid)
        self.made.append(stream)
        return stream

    def latest(self) -> Stream:
        return self.made[-1]


class Reader(F.FakeReader):
    def __init__(self, ax: F.CountingAX, on_front: Callable[[], None] | None = None) -> None:
        super().__init__(ax)
        self.pumps: list[float] = []
        self.on_front = on_front

    def front(self) -> dict:
        if self.on_front is not None:
            self.on_front()
        return super().front()

    def pump(self, seconds: float) -> None:
        self.pumps.append(seconds)


def counting_ax(during: Callable[[str], None] | None = None) -> F.CountingAX:
    ax = F.CountingAX(page_nodes(), during=during)
    ax.last_error = None
    return ax
