from __future__ import annotations

from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.planner import Call
from runtime.result import DONE, Result
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import FrontContext, Report
from runtime.snapshot import Element, Snapshot

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 7, "path": "/System/Applications/Notes.app"}
FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 3, "path": "/System/Library/CoreServices/Finder.app"}


class Desk:
    """A Mac of two apps: Notes opens a sheet that adds a row with the name typed in it."""

    dry_run = False
    point_origin = None

    def __init__(self) -> None:
        self.stop, self.app = StopFlag(), FINDER
        self.is_open, self.name, self.rows, self.ran = False, "", [], []
        self.renamed_button, self.confirm = "New folder", "OK"

    def pump(self, seconds: float) -> None:
        return None

    def front(self) -> dict:
        return dict(self.app)

    def wait_front(self, app: str, timeout: float = 0.0) -> bool:
        return True

    def screen(self) -> Snapshot:
        if self.app is FINDER:
            return Snapshot(dict(FINDER), "Files", [Element(1, "AXButton", "button", "Share", handle="share")])
        elements = [Element(1, "AXButton", "button", self.renamed_button, handle="new")]
        if self.is_open:
            elements += [Element(2, "AXTextField", "textfield", "Name", focused=True, value=self.name, handle="name"),
                         Element(3, "AXButton", "button", self.confirm, handle="ok")]
        elements += [Element(10 + place, "AXRow", "row", row, handle=row) for place, row in enumerate(self.rows)]
        return Snapshot(dict(NOTES), "Notes", elements)

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        if action.verb == "open_app":
            self.app = NOTES
        elif action.verb == "type":
            self.name = action.text or ""
        elif action.target == 1:
            self.is_open = True
        elif action.target == 3:
            self.rows, self.is_open, self.name = [*self.rows, self.name], False, ""
        return Result(DONE, action.line(), target_app=self.app["path"], app=self.app["name"])


class Planner:
    sees_content = True

    def __init__(self, replies: list[str], cloud: bool = True) -> None:
        self.replies, self.cloud, self.last = list(replies), cloud, Call()
        self.requests: list[tuple[str, list[str], str]] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str], notes: list[str] | None = None,
             system: str | None = None) -> Iterator[Action]:
        self.requests.append((transcript, list(notes or []), system or ""))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "")


class DeskSession(Session):
    chain_settle_s = chain_poll_s = chain_confirm_s = 0.0
    learn_later = staticmethod(lambda work: work())

    def __init__(self, desk: Desk, planner: Planner) -> None:
        super().__init__(planner, desk, desk, max_rounds=6, settle_s=0.0, log=lambda *_: None, watch_factory=lambda: None)
        self.desk = desk

    def _read_front(self, heard: object) -> Snapshot:
        return self.desk.screen()

    def _window_only(self) -> Snapshot:
        return self.desk.screen()

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None


LEARNING = ['open_app "Notes"', "press #1", 'type #2 "Taxes"\npress #3', "done"]
NAMING = 'note "1 create folder(name): makes a folder"'


def ask(request: str, replies: list[str], cloud: bool = True, desk: Desk | None = None) -> tuple[Report, Desk, Planner]:
    desk, planner = desk or Desk(), Planner(replies, cloud)

    return DeskSession(desk, planner).handle(request, "en"), desk, planner


def learned() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
