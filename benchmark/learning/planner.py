from __future__ import annotations

import re
from collections.abc import Iterator

from benchmark.learning.desk import Desk
from benchmark.learning.schema import Asked, Step
from runtime.actions import Action
from runtime.planner import Call
from runtime.snapshot import Snapshot

HEAD = re.compile(r"^(\d+) (\w+).*\((.*)\)$", re.MULTILINE)       # `1 folio new folder name ok(name)`
OFFERED = r'^run "{name}"((?: "\{{\w+\}}")*)  '


class ScriptedPlanner:
    cloud = sees_content = True

    def __init__(self, desk: Desk, asked: Asked, turn_seconds: float) -> None:
        """Know how the task is done here, and take the same time for every turn."""
        self.desk, self.asked, self.turn_seconds = desk, asked, turn_seconds
        self.last = Call()
        self.turns: list[str] = []
        self.namings: list[str] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, system: str | None = None) -> Iterator[Action]:
        """Name what was learned, use the learned skills that do the task, or take the steps this screen allows."""
        said = "\n".join(notes or ())
        self.last = Call(provider="scripted", model="scripted")
        if system is not None or snap is None:
            self.namings.append(transcript)
            yield from self._names(said)
            return

        self.turns.append(transcript)
        self.desk.clock.sleep(self.turn_seconds)
        runs = () if self.desk.taken else self._runs(said)
        yield from runs or self._steps(snap)
        if not self._left():
            yield Action("done")

    def _names(self, described: str) -> Iterator[Action]:
        names = {app.lower(): f"{name}({{}}): {name} in {app}" for app, name in self.asked.skills.items()}
        for number, app, parameters in HEAD.findall(described):
            yield Action("note", text=f"{number} {names[app].format(parameters)}")

    def _runs(self, notes: str) -> tuple[Action, ...]:
        """The lines that carry out the task with learned skills, none when one of them was not offered."""
        offers = {name: re.search(OFFERED.format(name=re.escape(name)), notes, re.MULTILINE)
                  for name in self.asked.skills.values()}
        if None in offers.values():
            return ()

        return tuple(Action("run", text=name, arguments=self._arguments(offer[1])) for name, offer in offers.items())

    def _arguments(self, places: str) -> tuple[str, ...]:
        return tuple(self.asked.others.get(name, self.asked.value) for name in re.findall(r"\w+", places))

    def _steps(self, snap: Snapshot) -> Iterator[Action]:
        shown = {element.handle: element.id for element in snap.elements}
        for step in self._left():
            if step.verb == "open_app":
                yield Action("open_app", text=step.text)
                return
            if step.control not in shown:
                return
            yield Action(step.verb, target=None if step.verb == "key" else shown[step.control], text=step.text or None)

    def _left(self) -> list[Step]:
        """The steps nobody took yet: a learned skill may have taken the first ones."""
        taken, left = list(self.desk.taken), []
        for step in self.asked.route.steps:
            if step in taken:
                taken.remove(step)
            elif step != Step("open_app", text=self.desk.state.app):
                left.append(step)

        return left
