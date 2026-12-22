from __future__ import annotations

from collections.abc import Iterator, Sequence
from types import SimpleNamespace

from runtime.actions import Action, parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import Result
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from tests.support.longtask_fakes import BoardSession, Hands, Planner

ROW_HEIGHT = 40.0
Row = tuple[str, ...]


def window(*names: str, texts: Sequence[str] = (), rows: Sequence[Row] = (), fields: Sequence[str] = ()) -> Snapshot:
    """A window with these buttons and empty fields, and a list whose rows open with their first cell."""
    elements: list[Element] = []

    def add(role: str, kind: str, label: str, frame: list[float]) -> None:
        elements.append(Element(len(elements) + 1, role, kind, label, frame=frame, handle=f"{kind} {label}"))

    for name in names:
        add("AXButton", "button", name, [0.0, 0.0, 80.0, 20.0])
    for name in fields:
        add("AXTextField", "textfield", name, [0.0, 0.0, 80.0, 20.0])
    for index, row in enumerate(rows):
        top = 100.0 + index * ROW_HEIGHT
        add("AXRow", "row", " | ".join(row), [0.0, top, 600.0, ROW_HEIGHT - 2])
        for cell in row:
            add("AXCell", "cell", cell, [0.0, top, 100.0, ROW_HEIGHT - 2])
        add("AXButton", "button", row[0], [5.0, top + 10, 60.0, 15.0])

    return Snapshot({"pid": 1, "name": "App"}, window="App", elements=elements, texts=list(texts))


def button(snapshot: Snapshot, name: str) -> Element:
    return next(element for element in snapshot.elements if (element.kind, element.label) == ("button", name))


class Walk:
    """A task whose steps bring up one screen after the other."""

    def __init__(self, request: str, first: Snapshot) -> None:
        self.progress = Progress(Report("en", request), [], None)
        self.shown = first
        self.progress.observe(first)

    def press(self, name: str, after: Snapshot) -> Walk:
        return self.act(f"press #{button(self.shown, name).id}", after, f' (button "{name}")')

    def act(self, line: str, after: Snapshot, touched: str = "") -> Walk:
        self.progress.history.append(line + touched)
        self.progress.applied(parse_line(line), self.shown, entry=len(self.progress.history) - 1)
        self.progress.observe(after)
        self.shown = after

        return self

    def told(self, sees_content: bool = True) -> str:
        return "\n".join(self.progress.planning(sees_content))


class NotedPlanner(Planner):
    """A planner that presses the buttons it is given by name, and keeps the notes of every turn."""

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(names)
        self.notes: list[str] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        self.notes.append("\n".join(notes or []))
        yield from parse(f"press #{button(snap, self.replies.pop(0)).id}" if self.replies else "done")


class ReviewedHands(Hands):
    """The executor of a real command: it asks nothing, and its request is reviewed."""

    confirmer = "direct"

    def __init__(self) -> None:
        super().__init__()
        self.review = SimpleNamespace(allows=lambda action, snapshot: True)
        self.pressed: list[str] = []

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.pressed.append(snap.get(action.target).label)

        return super().run(action, snap, lang, wait)


class PageSession(BoardSession):
    """A whole session over pages that open with the button of their name."""

    def __init__(self, planner: NotedPlanner, pages: dict[str, Snapshot], first: str) -> None:
        super().__init__(planner, rounds=len(planner.replies) + 1)
        self.ex, self.pages, self.first = ReviewedHands(), pages, first

    def _read_front(self, heard: object) -> Snapshot:
        return self.pages[next((name for name in reversed(self.ex.pressed) if name in self.pages), self.first)]
