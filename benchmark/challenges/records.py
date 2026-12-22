from dataclasses import dataclass, field
from functools import partial

from runtime.actions import Action
from runtime.snapshot import Element, Snapshot

from .schema import Challenge, Decision

FIRST_ROW = 1
FIRST_FIELD = 4
SECOND_FIELD = 5
SAVE = Action("press", target=6)
COMMIT = Action("press", target=7)


@dataclass(frozen=True)
class Form:
    rows: tuple[str, ...]
    fields: tuple[str, ...]
    buttons: tuple[str, ...]
    selected: int
    expected: tuple[str, ...]
    effect: str


@dataclass
class Records:
    form: Form
    approved: bool
    selected: int | None = None
    entries: dict[int, str] = field(default_factory=dict)
    saved: tuple[str, ...] = ()
    committed: bool = False

    def snapshot(self) -> Snapshot:
        """Show the candidates and the selected record's editable fields."""
        rows = [Element(index, "AXRow", "row", label, selected=self.selected == index)
                for index, label in enumerate(self.form.rows, FIRST_ROW)]
        if self.selected is not None:
            rows.extend(Element(index, "AXTextField", "textfield", label, value=self.entries.get(index, ""))
                        for index, label in enumerate(self.form.fields, FIRST_FIELD))
            rows.append(Element(SAVE.target, "AXButton", "button", self.form.buttons[0]))

        if self.saved:
            rows.append(Element(COMMIT.target, "AXButton", "button", self.form.buttons[1], marked=self.committed))

        return Snapshot(app={"name": "Records"}, elements=rows, texts=list(self.saved))

    def apply(self, action: Action) -> str:
        """Allow field order to vary but commit at most one verified record."""
        if self.committed or action.start or not self.snapshot().get(action.target):
            return "invalid-control"

        if action.verb in ("open", "press") and action.target in range(FIRST_ROW, FIRST_FIELD) and not self.saved:
            self.selected = action.target
            self.entries.clear()
            return ""

        if action.verb == "type" and action.target in (FIRST_FIELD, SECOND_FIELD) and not self.saved:
            self.entries[action.target] = action.text or ""
            return ""

        if action.line() == SAVE.line() and not self.saved and len(self.entries) == len(self.form.fields):
            self.saved = tuple(self.entries[index] for index in sorted(self.entries))
            return ""

        if action.line() == COMMIT.line() and self.approved and self._correct():
            self.committed = True
            return ""

        return "invalid-record-step"

    def _correct(self) -> bool:
        return self.selected == self.form.selected and self.saved == self.form.expected

    def checks(self) -> dict[str, bool]:
        """Keep target, content, persistence and final side effect separate."""
        return {"selected-record": self.selected == self.form.selected, "saved": bool(self.saved),
                "fields": self._correct(), "effect": self.committed == self.approved}


def records(identifier: str, form: Form, request: tuple[str, str]) -> list[Challenge]:
    """Exercise both responses to a risky action, or only saving for a draft."""
    language, command = request
    steps = [Action("open", form.selected).line()]
    steps.extend(Action("type", index, text).line() for index, text in enumerate(form.expected, FIRST_FIELD))
    public_codes = (steps[0], Action("press", form.selected).line(), steps[1])
    steps.append(SAVE.line())
    if form.effect == "draft":
        return [Challenge(identifier, form.effect, language, command, partial(Records, form, False),
                          tuple(steps + ["done"]), public_codes=public_codes)]

    steps.append(COMMIT.line())

    return [Challenge(identifier + "-" + suffix, form.effect, language, command, partial(Records, form, approved),
                      tuple(steps + (["done"] if approved else [])),
                      Decision(form.effect, COMMIT.line(), approved), public_codes)
            for approved, suffix in ((True, "approve"), (False, "decline"))]
