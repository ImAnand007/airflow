from __future__ import annotations

from collections.abc import Iterator, Sequence

from benchmark.speed.clock import SimulatedClock
from benchmark.speed.schema import AppBehavior
from runtime.actions import Action, parse_line
from runtime.result import DONE, Result
from runtime.safety import StopFlag, classify
from runtime.snapshot import Snapshot
from vendor.opendive.mac.ax import MacReader

REACTED_HANDLE = "result"
REACTED_COUNT_HANDLE = "result count"
REACTED_FRAME = [40.0, 200.0, 70.0, 22.0]
REACTED_COUNT_FRAME = [40.0, 240.0, 70.0, 22.0]


class SimulatedUsage:
    def __init__(self) -> None:
        self.model_ms = 0.0
        self.app_ms = 0.0


class SimulatedBrain:
    cloud = False
    sees_content = True
    single_action = False
    last = None

    def __init__(self, replies: Sequence[Sequence[str]], clock: SimulatedClock, usage: SimulatedUsage,
                 first_line_ms: float, line_gap_ms: float) -> None:
        self.replies, self.clock, self.usage = list(replies), clock, usage
        self.first_line_ms, self.line_gap_ms = first_line_ms, line_gap_ms
        self.calls = 0

    def plan(self, lang: str, transcript: str, snap: object, history: list[str],
             picture: str | None = None) -> Iterator[Action]:
        """Yield the lines of the next scripted reply, spending the model's simulated time."""
        self.calls += 1
        reply = self.replies.pop(0) if self.replies else ("done",)
        for index, line in enumerate(reply):
            gap_in_ms = self.first_line_ms if index == 0 else self.line_gap_ms
            self.clock.sleep(gap_in_ms / 1000.0)
            self.usage.model_ms += gap_in_ms
            action = parse_line(line)
            if action is not None:
                yield action


class SimulatedApp:
    def __init__(self, behavior: AppBehavior, pid: int = 4242, clock: SimulatedClock | None = None) -> None:
        self.behavior, self.pid, self.clock = behavior, pid, clock
        self._has_reacted = False
        self._reactions = 0
        self._changed_at = 0.0
        self._pressed: set[str] = set()
        self._nodes: dict | None = None
        self._nodes_show_change = False

    def front(self) -> dict:
        """The app record a reader hands to the loop."""
        return {"name": self.behavior.name, "bundle_id": self.behavior.bundle_id, "pid": self.pid,
                "path": f"/Applications/{self.behavior.name}.app", "regular": True}

    def react(self, pressed: object = None) -> None:
        """Show what came of the action that was run, once its report delay has passed."""
        self._has_reacted = True
        if self.behavior.disables_pressed and isinstance(pressed, str):
            self._pressed.add(pressed)
        self._reactions += 1
        self._nodes = None
        self._changed_at = self._now() + self.behavior.report_delay_ms / 1000.0

    def nodes(self) -> dict:
        """The accessibility nodes of what the app shows now, kept for one reading."""
        shows_change = self._has_reacted and self._shows_its_change()
        if self._nodes is None or shows_change != self._nodes_show_change:
            self._nodes = self._read_nodes()
            self._nodes_show_change = shows_change
        return self._nodes

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else 0.0

    def _shows_its_change(self) -> bool:
        return self._now() >= self._changed_at

    def _read_nodes(self) -> dict:
        handles = [f"button {index}" for index in range(len(self.behavior.labels))]
        children = ["search", *handles]
        if self._has_reacted and self._shows_its_change():
            children.extend((REACTED_HANDLE, REACTED_COUNT_HANDLE))
        nodes = {"app": {"AXFocusedWindow": "window", "AXMenuBar": None},
                 "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow",
                            "AXTitle": self.behavior.name, "AXFrame": [0.0, 0.0, 1200.0, 800.0],
                            "AXChildren": children},
                 "search": {"AXRole": "AXTextField", "AXTitle": "Search",
                            "AXFrame": [40.0, 80.0, 400.0, 22.0]}}
        for index, handle in enumerate(handles):
            nodes[handle] = {"AXRole": "AXButton", "AXTitle": self.behavior.labels[index],
                             "AXFrame": [40.0 + index * 90.0, 140.0, 70.0, 22.0],
                             "AXEnabled": handle not in self._pressed}
        if self._has_reacted and self._shows_its_change():
            nodes[REACTED_HANDLE] = {"AXRole": "AXButton", "AXTitle": self.behavior.reacts_with,
                                     "AXFrame": REACTED_FRAME}
            nodes[REACTED_COUNT_HANDLE] = {"AXRole": "AXButton",
                                           "AXTitle": f"{self.behavior.reacts_with} {self._reactions}",
                                           "AXFrame": REACTED_COUNT_FRAME}
        return nodes


class SimulatedBackend:
    last_error = 0

    def __init__(self, app: SimulatedApp) -> None:
        self.app = app

    def app_element(self, pid: int) -> str:
        return "app"

    def pid_of(self, element: object) -> int:
        return self.app.pid

    def attr_raw(self, element: object, name: str) -> object:
        return self.app.nodes().get(element, {}).get(name)

    def attr(self, element: object, name: str) -> object:
        return self.attr_raw(element, name)

    def attrs(self, element: object, names: Sequence[str]) -> dict:
        node = self.app.nodes().get(element, {})
        return {name: node.get(name) for name in names}

    def element_at(self, pid: int, x: float, y: float) -> object:
        """The control whose frame holds a point, or the window."""
        nodes = self.app.nodes()
        found = (handle for handle in nodes["window"]["AXChildren"] if _holds(nodes[handle]["AXFrame"], x, y))

        return next(found, "window")

    def set_attr(self, element: object, name: str, value: object) -> int:
        return 0


def _holds(frame: Sequence[float], x: float, y: float) -> bool:
    left, top, width, height = frame

    return left <= x <= left + width and top <= y <= top + height


class SimulatedReader(MacReader):
    def __init__(self, app: SimulatedApp, clock: SimulatedClock) -> None:
        self.app, self.clock, self.ax = app, clock, SimulatedBackend(app)

    def front(self) -> dict:
        return self.app.front()

    def actual_front(self) -> dict:
        return self.app.front()

    def pump(self, seconds: float = 0.05) -> None:
        self.clock.sleep(seconds)


class SimulatedExecutor:
    dry_run = False
    last_opened = None

    def __init__(self, app: SimulatedApp, clock: SimulatedClock, usage: SimulatedUsage,
                 app_delay_ms: float) -> None:
        self.app, self.clock, self.usage, self.app_delay_ms = app, clock, usage, app_delay_ms
        self.stop = StopFlag()
        self.started_at = 0.0
        self.first_action_ms: float | None = None
        self.model_ms_at_first_action = 0.0
        self.ran: list[str] = []

    def run(self, action: Action, snap: object, lang: str, wait: bool = True) -> Result:
        """Classify the risk locally, spend the app delay, and report the action as done."""
        line = action.line()
        if self.first_action_ms is None:
            self.first_action_ms = round((self.clock.now() - self.started_at) * 1000.0, 1)
            self.model_ms_at_first_action = self.usage.model_ms
        self.ran.append(line)
        risk = classify(action, snap)
        self.clock.sleep(self.app_delay_ms / 1000.0)
        self.usage.app_ms += self.app_delay_ms
        target = snap.get(action.target) if isinstance(snap, Snapshot) and action.target is not None else None
        self.app.react(target.handle if target is not None else None)
        return Result(DONE, line, risk=risk.kind if risk is not None else None, ms=self.app_delay_ms)
