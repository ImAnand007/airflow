from __future__ import annotations

from runtime.binding import Binding
from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from runtime.world.explore import explore

APP = "com.example.settings"
TABS = {"Display": {"Colors": "Calibrate", "Layout": "Arrange"}, "Sound": {"Output": "Balance", "Input": "Gain"},
        "Power": {}}


class Settings:
    """An app whose places open panes, each with tabs of its own that remember the one that was showing."""

    def __init__(self, panes: dict[str, dict[str, str]], shown: str, kind: str = "tab") -> None:
        self.panes, self.shown, self.kind = panes, shown, kind
        self.inner = {pane: next(iter(tabs), "") for pane, tabs in panes.items()}
        self.extra: list[Element] = []
        self.ran: list[str] = []
        self.now, self.seconds_per_press = 0.0, 0.0
        self.url = ""

    def look(self) -> Snapshot:
        region = "sidebar" if self.kind == "row" else ""
        elements = [Element(0, "", self.kind, label, region=region, selected=label == self.shown,
                            child_derived=self.kind == "row") for label in self.panes]
        tabs = self.panes[self.shown]
        elements += [Element(0, "", "tab", label, selected=label == self.inner[self.shown]) for label in tabs]
        elements += [Element(0, "", "button", tabs[label]) for label in tabs if label == self.inner[self.shown]]
        elements += self.extra
        for number, element in enumerate(elements, start=1):
            element.id = number

        return Snapshot({"bundle_id": APP, "pid": 7}, "Settings", elements, binding=Binding("window", url=self.url))

    def run(self, action, snapshot, lang_code) -> Result:
        label = snapshot.get(action.target).label
        self.ran.append(label)
        self.now += self.seconds_per_press
        if label in self.panes:
            self.shown = label
        else:
            self.inner[self.shown] = label

        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        self.now += seconds

    def explore(self) -> dict[str, tuple[str, ...]]:
        return explore(self, self.look, self.pump, lambda: False, APP, clock=lambda: self.now)
