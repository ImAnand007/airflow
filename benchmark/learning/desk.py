from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from benchmark.learning.schema import START, App, Control, Step
from runtime.actions import Action
from runtime.result import DONE, STALE, Result
from runtime.safety import StopFlag, classify
from runtime.snapshot import Element, Snapshot

ROLES = {"button": "AXButton", "textfield": "AXTextField", "textarea": "AXTextArea", "row": "AXRow",
         "checkbox": "AXCheckBox", "tab": "AXTab"}
FIELDS = frozenset(("textfield", "textarea"))
READ_SECONDS = 0.03
REACTION_SECONDS = 0.15              # between an action and the screen that shows what it did


class Clock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def now(self) -> float:
        """The simulated time: only waits move it, so every run gives the same numbers."""
        return self.seconds

    def sleep(self, seconds: float) -> None:
        """Let simulated time go by."""
        self.seconds += max(seconds, 0.0)


@dataclass(frozen=True)
class State:
    app: str
    screen: str = START
    focus: str = ""
    typed: Mapping[str, str] = field(default_factory=dict)
    left: tuple[tuple[str, str], ...] = ()       # the app and what was done in it


class Desk:
    dry_run = False
    point_origin = None

    def __init__(self, apps: tuple[App, ...], clock: Clock) -> None:
        """Show the first app; the others are opened by name."""
        self.apps, self.clock, self.stop = {app.name: app for app in apps}, clock, StopFlag()
        self.state = self.shown = State(apps[0].name)
        self.shows_at = 0.0
        self.taken: list[Step] = []

    def pump(self, seconds: float) -> None:
        self.clock.sleep(seconds)

    def front(self) -> dict[str, object]:
        """The app record a reader hands to the loop."""
        return self._record(self.state.app)

    def screen(self) -> Snapshot:
        """Read what is on the screen, which shows a press or a key only a moment after it ran."""
        self.clock.sleep(READ_SECONDS)
        if self.clock.now() >= self.shows_at:
            self.shown = self.state
        elements = [self._element(number, control) for number, control in enumerate(self._controls(self.shown), 1)]

        return Snapshot(self._record(self.shown.app), self.shown.app, elements, texts=[self.shown.screen])

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        """Do what a line says to the control it was aimed at, or nothing when that one is gone."""
        element = snap.get(action.target) if snap is not None and action.target is not None else None
        key = str(element.handle) if element is not None else self.state.focus
        control = next((one for one in self._controls(self.state) if one.key == key), None)
        if action.verb != "open_app" and control is None:
            return Result(STALE, action.line(), "its control is gone")

        risk = classify(action, snap)
        self.state = self._after(action, control)
        self.shows_at = self.clock.now() + (0.0 if action.verb == "type" else REACTION_SECONDS)
        self.taken.append(Step(action.verb, control.key if action.verb != "open_app" else "", action.text or ""))

        return Result(DONE, action.line(), risk=risk.kind if risk else None, app=self.state.app)

    def _after(self, action: Action, control: Control | None) -> State:
        if action.verb == "open_app" or control is None:
            return State(action.text or "", left=self.state.left)
        if action.verb == "type":
            return replace(self.state, focus=control.key, typed={**self.state.typed, control.key: action.text or ""})
        if action.verb == "press" and control.kind in FIELDS:
            return replace(self.state, focus=control.key)

        return self._activated(control)

    def _activated(self, control: Control) -> State:
        left, done = self.state.left, (self.state.app, control.leaves.format_map(self.state.typed))
        if control.kind == "checkbox" and done in left:
            left = tuple(one for one in left if one != done)
        elif control.leaves:
            left = (*left, done)
        screen = control.opens or self.state.screen
        fields = [one.key for one in self.apps[self.state.app].screens[screen] if one.kind in FIELDS]

        return replace(self.state, screen=screen, focus=fields[0] if fields else "", typed={}, left=left)

    def _controls(self, state: State) -> list[Control]:
        """The controls of a screen, and on the first one of an app a row for each thing made in it."""
        screens = self.apps[state.app].screens
        ticked = {one.leaves for controls in screens.values() for one in controls if one.kind == "checkbox"}
        rows = [Control(text, "row", text) for app, text in state.left if app == state.app and text not in ticked]

        return [*screens[state.screen], *(rows if state.screen == START else ())]

    def _element(self, number: int, control: Control) -> Element:
        is_ticked = control.kind == "checkbox" and (self.shown.app, control.leaves) in self.shown.left
        is_open = control.kind == "tab" and control.opens == self.shown.screen

        return Element(number, ROLES[control.kind], control.kind, control.label, handle=control.key,
                       value=self.shown.typed.get(control.key, ""), focused=control.key == self.shown.focus,
                       selected=is_ticked or is_open)

    def _record(self, name: str) -> dict[str, object]:
        return {"name": name, "bundle_id": f"example.{name.lower()}", "pid": 1 + list(self.apps).index(name),
                "path": f"/Applications/{name}.app"}
