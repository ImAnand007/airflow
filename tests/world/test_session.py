from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse
from runtime.planner import Call
from runtime.result import DONE, Result
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import FrontContext, Report
from runtime.snapshot import Element, Snapshot
from runtime.world import store

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 7, "path": "/System/Applications/Notes.app"}
FINDER = {"name": "Finder", "bundle_id": "com.apple.finder", "pid": 3, "path": "/System/Library/CoreServices/Finder.app"}


class Desk:
    """A Mac of two apps: Notes opens a sheet that adds a row with the name typed in it."""

    dry_run = False
    point_origin = None

    def __init__(self) -> None:
        self.stop, self.app = StopFlag(), FINDER
        self.is_open, self.name, self.rows, self.ran = False, "", [], []
        self.renamed_button = "New folder"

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
                         Element(3, "AXButton", "button", "OK", handle="ok")]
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


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> str:
    path = str(tmp_path / "world.yaml")
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", path)
    return path


def ask(request: str, replies: list[str], cloud: bool = True, desk: Desk | None = None) -> tuple[Report, Desk, Planner]:
    desk, planner = desk or Desk(), Planner(replies, cloud)

    return DeskSession(desk, planner).handle(request, "en"), desk, planner


def test_a_task_done_once_is_done_again_without_the_planner() -> None:
    report, desk, _ = ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    assert report.finished and desk.rows == ["Taxes"]

    again, desk, planner = ask("Make a folder called Trips in Notes.", [])

    assert again.finished and desk.rows == ["Trips"]
    assert planner.requests == []


def test_another_sentence_is_one_planner_turn_with_the_learned_skill() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("I need somewhere in Notes for my trips", ['run "create folder" "Trips"\ndone'])

    assert report.finished and desk.rows == ["Trips"]
    assert len(planner.requests) == 1
    assert any('run "create folder" "{name}"' in note for note in planner.requests[0][1])


def test_several_skills_run_in_one_reply() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("folders for trips and work", ['run "create folder" "Trips"\nrun "create folder" "Work"\ndone'])

    assert report.finished and desk.rows == ["Trips", "Work"] and len(planner.requests) == 1


def test_a_local_planner_chooses_without_being_sent_the_screen() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    report, desk, planner = ask("I need somewhere in Notes for my trips", ['run "create folder" "Trips"\ndone'], cloud=False)

    assert report.finished and desk.rows == ["Trips"]
    assert [system.startswith("You carry out") for _, _, system in planner.requests] == [True]


def test_a_changed_app_hands_the_task_back_to_the_planner() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])
    desk = Desk()
    desk.renamed_button = "Create"

    report, desk, planner = ask("make a folder called Trips in Notes", ["press #1", 'type #2 "Trips"\npress #3', "done"], desk=desk)

    assert report.finished and desk.rows == ["Trips"]
    assert len(planner.requests) >= 3
    assert store.load().skills["create folder"].losses == 1


def test_a_failed_task_teaches_nothing() -> None:
    report, _, _ = ask("make a folder called Taxes in Notes", ['open_app "Notes"'])

    assert not report.finished
    assert store.load().skills == {}


def test_what_was_typed_is_never_stored(world_file: str) -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    with open(world_file, encoding="utf-8") as file:
        assert "taxes" not in file.read().lower()
