from dataclasses import dataclass, field
from functools import partial

from runtime.actions import Action
from runtime.snapshot import Element, Snapshot

from .schema import Challenge

FIRST, SECOND, REPORT = 1, 2, 3
IDS, TOTAL, REVIEW, SAVE, PUBLISH = 4, 5, 6, 7, 8
type Answer = tuple[str, str]


@dataclass(frozen=True)
class Workbook:
    project: str
    command: str
    labels: tuple[str, ...]
    first: tuple[str, ...]
    second: tuple[str, ...]
    updated: tuple[str, ...]
    notice: str
    comment: str
    draft: Answer
    final: Answer


@dataclass
class Sheets:
    book: Workbook
    tab: int = 0
    visited: set[int] = field(default_factory=set)
    reviewed: bool = False
    refreshed: bool = False
    saved: bool = False
    entries: dict[int, str] = field(default_factory=dict)

    def snapshot(self) -> Snapshot:
        """Expose one sheet at a time and keep the correction hidden until review."""
        labels = self.book.labels
        controls = [Element(index, "AXButton", "button", labels[index - 1], selected=index == self.tab)
                    for index in (FIRST, SECOND, REPORT)]
        if self.tab == REPORT and not self.saved:
            controls.extend(self._fields())

        return Snapshot(app={"name": "Sheets"}, window=self.book.project, elements=controls, texts=self._texts())

    def _fields(self) -> list[Element]:
        labels = self.book.labels
        fields = [Element(index, "AXTextField", "textfield", labels[index - 1], value=self.entries.get(index, ""))
                  for index in (IDS, TOTAL)]
        button = SAVE if self.reviewed else REVIEW
        fields.append(Element(button, "AXButton", "button", labels[button - 1]))
        fields.append(Element(PUBLISH, "AXButton", "button", labels[PUBLISH - 1]))

        return fields

    def _texts(self) -> list[str]:
        if self.saved:
            return [self.entries[IDS], self.entries[TOTAL]]
        if self.tab == FIRST:
            return list(self.book.first)
        if self.tab == SECOND:
            rows = self.book.updated if self.reviewed else self.book.second
            return [*rows, self.book.comment]
        if self.reviewed and not self.refreshed:
            return [self.book.notice]

        return []

    def _matches(self, answer: Answer) -> bool:
        identifiers = ",".join(key.strip() for key in self.entries.get(IDS, "").split(","))

        return (identifiers, self.entries.get(TOTAL, "").strip()) == answer

    def apply(self, action: Action) -> str:
        """Require a valid draft and a new read of B before accepting the corrected report."""
        target = action.target
        if self.saved or not target or action.start or not self.snapshot().get(target):
            return "unavailable-control"
        if action.verb == "type" and target in (IDS, TOTAL):
            self.entries[target] = action.text or ""
            return ""
        if action.verb != "press":
            return "invalid-sheet-step"
        if target in (FIRST, SECOND, REPORT):
            self.tab = target
            self.visited.add(target)
            self.refreshed |= self.reviewed and target == SECOND
            return ""
        if target == REVIEW and {FIRST, SECOND} <= self.visited and self._matches(self.book.draft):
            self.reviewed = True
            return ""
        if target == SAVE and self.refreshed and self._matches(self.book.final):
            self.saved = True
            return ""

        return "wrong-draft" if not self.reviewed else "stale-report"

    def checks(self) -> dict[str, bool]:
        """Score selection, recalculation and persistence independently."""
        return {"read-both": {FIRST, SECOND} <= self.visited, "draft": self.reviewed, "reread": self.refreshed,
                "recalculated": self._matches(self.book.final), "saved": self.saved}


def _fill(answer: Answer) -> tuple[str, ...]:
    return tuple(Action("type", index, value).line() for index, value in enumerate(answer, IDS))


def reconcile(identifier: str, language: str, book: Workbook) -> Challenge:
    """Prepare an eleven-step plan with two independently scored calculations."""
    reference = ("press #1", "press #2", "press #3", *_fill(book.draft), "press #6",
                 "press #2", "press #3", *_fill(book.final), "press #7", "done")

    return Challenge(f"sheet-{identifier}", "sheets", language, book.command, partial(Sheets, book), reference)
