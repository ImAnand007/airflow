from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from runtime.actions import Action, parse_line
from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from runtime.world.controls import is_shown
from runtime.world.perform import Performer
from runtime.world.schema import App, Outcome, Skill, World

FINDER, NOTES = "com.apple.finder", "com.apple.Notes"
APPS = {FINDER: App(FINDER, "Finder"), NOTES: App(NOTES, "Notes")}
ROLES = {"button": "AXButton", "textfield": "AXTextField", "textarea": "AXTextArea", "row": "AXRow",
         "menu": "AXMenuItem", "checkbox": "AXCheckBox", "tab": "AXTab", "radio": "AXRadioButton", "link": "AXLink"}


def control(described: str, **state) -> Element:
    named = parse_line(f"press {described}")
    return Element(0, ROLES[named.kind], named.kind, named.label, handle=described, **state)


def screen(*controls: str | Element, app: str = FINDER, **state) -> Snapshot:
    elements = [control(one) if isinstance(one, str) else one for one in controls]
    for number, element in enumerate(elements, 1):
        element.id = number

    return Snapshot({"name": APPS[app].name, "bundle_id": app, "pid": len(app)}, elements=elements, **state)


def field(described: str, **state) -> Element:
    return control(described, focused=True, **state)


class Mac:
    def __init__(self, first: Snapshot) -> None:
        self.now = 0.0
        self.shown = first
        self.coming: list[tuple[float, Snapshot]] = []
        self.effects: dict[str, list[tuple[float, Snapshot]]] = {}
        self.answers: dict[str, list[Result]] = {}
        self.ran: list[str] = []
        self.ran_at: list[float] = []
        self.looks = 0
        self.stop_at: float | None = None
        self.forbidden: frozenset[str] = frozenset()

    def on(self, line: str, *screens: tuple[float, Snapshot]) -> None:
        self.effects[line] = list(screens)

    def look(self) -> Snapshot:
        self.now += 0.01
        self.looks += 1
        while self.coming and self.coming[0][0] <= self.now:
            self.shown = self.coming.pop(0)[1]
        return self.shown

    def pump(self, seconds: float) -> None:
        self.now += seconds

    def stopped(self) -> bool:
        return self.stop_at is not None and self.now >= self.stop_at

    def run(self, action: Action, snap: Snapshot | None, lang_code: str) -> Result:
        assert snap is None or snap is self.shown
        element = snap.get(action.target) if snap is not None and action.target is not None else None
        line = action.line() if element is None else action.line().replace(f"#{action.target}", str(element.handle))
        answers = self.answers.get(line)
        result = answers.pop(0) if answers else Result(DONE, line, target_app="/Applications/Front.app")
        if result.ok:
            self.ran.append(line)
            self.ran_at.append(self.now)
            self.coming = [(self.now + delay, shown) for delay, shown in self.effects.get(line, [])]
        return result


def perform(mac: Mac, line: str, *skills: Skill, effects: Mapping[str, tuple[str, ...]] | None = None,
            planned_on: Snapshot | None = None) -> Outcome:
    apps = {bundle: replace(app, effects=dict(effects or {})) for bundle, app in APPS.items()}
    world = World(apps, {skill.name: skill for skill in skills})
    performer = Performer(mac, mac.look, mac.pump, lambda: mac.now, mac.stopped,
                          lambda step: step.verb not in mac.forbidden,
                          lambda step: planned_on is None or is_shown(step, planned_on))
    return performer.perform(parse_line(line), world, "en")


def skill(*lines: str, name: str = "new", app: str = FINDER, **fields) -> Skill:
    return Skill(name, app, tuple(parse_line(line) for line in lines), **fields)


def run_new(mac: Mac, *lines: str, **fields) -> Outcome:
    return perform(mac, 'run "new"', skill(*lines, **fields))
