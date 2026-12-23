from __future__ import annotations

from collections.abc import Callable, Sequence

from benchmark.speed.clock import SimulatedClock
from benchmark.speed.fakes import SimulatedApp, SimulatedBackend
from benchmark.speed.sequence import CountingReader, WindowInfo, WindowStats
from runtime.desktopstate import ObservedNotification
from runtime.screencache import ScreenCache
from vendor.opendive.mac.walk import Limits

TREE_READ_MS = 100.0
QUESTION_MS = 1.0
CHANGE = "AXValueChanged"

Listener = Callable[[ObservedNotification], None]


class SimulatedNotices:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.heard = 1
        self.last_at = 0.0
        self._listeners: list[Listener] = []

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        self._listeners.clear()

    def on_notification(self, listener: Listener) -> None:
        """Keep a listener that is told of every change."""
        self._listeners.append(listener)

    def tell(self, at: float) -> None:
        """Say that something in the page changed."""
        self.heard += 1
        self.last_at = at
        for listener in tuple(self._listeners):
            listener(ObservedNotification(self.pid, CHANGE, at))


class PricedBackend(SimulatedBackend):
    def __init__(self, app: SimulatedApp, clock: SimulatedClock) -> None:
        super().__init__(app)
        self.clock = clock
        self.is_walking = False

    def attr_raw(self, element: object, name: str) -> object:
        """Answer one question about one control, at its price unless a whole walk already paid for it."""
        self._spend()

        return super().attr_raw(element, name)

    def attrs(self, element: object, names: Sequence[str]) -> dict:
        """Answer several attributes of one control in one question."""
        self._spend()

        return super().attrs(element, names)

    def element_at(self, pid: int, x: float, y: float) -> object:
        """Answer what is at a point of the screen."""
        self._spend()

        return super().element_at(pid, x, y)

    def _spend(self) -> None:
        if not self.is_walking:
            self.clock.sleep(QUESTION_MS / 1000.0)


class PricedReader(CountingReader):
    def __init__(self, app: SimulatedApp, clock: SimulatedClock) -> None:
        super().__init__(app, clock)
        self.ax = PricedBackend(app, clock)
        self.notices: SimulatedNotices | None = None

    def listens(self) -> ScreenCache:
        """The app watches of a page that says something changed while every read of it is taken."""
        def made(pid: int) -> SimulatedNotices:
            self.notices = SimulatedNotices(pid)
            return self.notices

        return ScreenCache(make_observer=made, clock=self.clock.now)

    def window(self, pid: int, limits: Limits | None = None) -> tuple[WindowInfo, WindowStats]:
        """Read the simulated tree and spend what a walk of a page costs."""
        self.ax.is_walking = True
        read = super().window(pid, limits)
        self.ax.is_walking = False

        self.clock.sleep(TREE_READ_MS / 1000.0)
        if self.notices is not None:
            self.notices.tell(self.clock.now())

        return read
