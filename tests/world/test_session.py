from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse
from runtime.planner import Call
from runtime.result import DONE, Result
from runtime.revision import Revision
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import FrontContext, Report
from runtime.snapshot import Element, Snapshot
from runtime.world import store
from runtime.world.schema import App, World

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
    assert store.load().skills["create folder"].steps[0].line() == 'press button "Create"'


def test_a_skill_the_planner_had_to_finish_is_whole_again_the_next_time() -> None:
    learned()
    desk = Desk()
    desk.confirm = "Create"
    ask("make a folder called Trips in Notes", ["press #3", "done"], desk=desk)
    assert desk.rows == ["Trips"]

    report, desk, planner = ask("make a folder called Work in Notes", [], desk=desk)

    assert report.finished and desk.rows == ["Trips", "Work"]
    assert planner.requests == [] and list(store.load().skills) == ["create folder"]


def test_a_task_that_did_not_end_well_repairs_nothing() -> None:
    learned()
    before = store.load().skills["create folder"].steps
    desk = Desk()
    desk.confirm = "Create"

    report, _, _ = ask("make a folder called Trips in Notes", ["press #3"], desk=desk)

    assert desk.rows == ["Trips"] and not report.finished
    assert store.load().skills["create folder"].steps == before
    assert store.load().skills["create folder"].losses == 1


def test_a_failed_task_teaches_nothing() -> None:
    report, _, _ = ask("make a folder called Taxes in Notes", ['open_app "Notes"'])

    assert not report.finished
    assert store.load().skills == {}


def test_what_was_typed_is_never_stored(world_file: str) -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])

    with open(world_file, encoding="utf-8") as file:
        assert "taxes" not in file.read().lower()


def learned() -> None:
    ask("make a folder called Taxes in Notes", [*LEARNING, NAMING])


def test_a_request_learned_in_one_app_is_not_carried_out_in_another() -> None:
    desk = Desk()
    desk.app = NOTES
    ask("make a folder called Taxes", ["press #1", 'type #2 "Taxes"\npress #3', "done", NAMING], desk=desk)
    assert store.load().requests

    _, desk, planner = ask("make a folder called Trips", ['answer "Not here"\ndone'])

    assert desk.ran == [] and planner.requests


def test_a_request_that_already_began_is_not_carried_out_again() -> None:
    learned()
    desk, planner = Desk(), Planner(['answer "It is there"\ndone'])

    DeskSession(desk, planner).handle("make a folder called Trips in Notes", "en", history=['open_app "Notes"'])

    assert desk.ran == [] and planner.requests


def test_a_request_that_began_elsewhere_teaches_the_skill_and_not_the_words() -> None:
    desk, planner = Desk(), Planner([*LEARNING, NAMING])

    DeskSession(desk, planner).handle("make a folder called Taxes in Notes", "en", history=["key cmd+t"])

    assert store.load().skills and not store.load().requests


def test_a_plan_made_before_a_replay_that_failed_is_dropped() -> None:
    learned()
    desk, planner = Desk(), Planner(['answer "I could not"\ndone'])
    desk.confirm = "Create"

    DeskSession(desk, planner).handle("make a folder called Trips in Notes", "en", first_snap=desk.screen(),
                                      first_plan=[Action("press", target=1)])

    assert desk.ran.count("press #1") == 1


@pytest.mark.parametrize("reply", [None, 'run "create folder" "Trips"'])
def test_a_sentence_that_may_not_open_apps_does_not_open_one_with_a_skill(reply: str | None) -> None:
    learned()
    desk, planner = Desk(), Planner([reply or 'answer "No"\ndone', 'answer "No"\ndone'])

    DeskSession(desk, planner).handle("make a folder called Trips in Notes" if reply is None else "folders and trips",
                                      "en", forbid=("open_app", "open_url", "open_path"))

    assert desk.ran == []


def test_a_replay_ends_when_the_words_are_no_longer_the_request() -> None:
    learned()
    desk, planner = Desk(), Planner([])
    session = DeskSession(desk, planner)
    session.revision = Revision()
    run = desk.run
    desk.run = lambda *given, **named: (run(*given, **named), session.revision.change())[0]

    report = session.handle("make a folder called Trips in Notes", "en")

    assert report.stopped and desk.ran == ['open_app "Notes"']


def test_saved_guide_mode_replays_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    learned()
    monkeypatch.setattr("runtime.preferences.mode", lambda: "guide")

    _, desk, _ = ask("make a folder called Trips in Notes", ['answer "Press New folder"\ndone'])

    assert desk.ran == [] and store.load().skills["create folder"].losses == 0


def test_done_after_an_ordinary_line_and_a_named_one_ends_the_task() -> None:
    desk = Desk()
    desk.app = NOTES

    report, desk, planner = ask("a folder called Taxes", ['press #1\ntype textfield "Name" "Taxes"\npress button "OK"\ndone'],
                                desk=desk)

    assert report.finished and desk.rows == ["Taxes"]
    assert [system for _, _, system in planner.requests].count("") == 1


class MenuDesk(Desk):
    def screen(self) -> Snapshot:
        shown = super().screen()
        if self.app is NOTES:
            shown.add([Element(1000, "AXMenuItem", "menu", "File > New Folder", shortcut="cmd+n", handle="menu")])
        return shown


def test_a_command_of_an_app_that_is_not_open_yet_is_in_the_first_plan() -> None:
    store.save(World({NOTES["bundle_id"]: App(NOTES["bundle_id"], "Notes", commands={"File > New Folder": "cmd+n"})}))

    _, desk, planner = ask("new folder in Notes", ['open_app "Notes"\npress menu "File > New Folder"\ndone'], desk=MenuDesk())

    assert any('press menu "File > New Folder" (cmd+n, Notes)' in note for note in planner.requests[0][1])
    assert desk.ran == ['open_app "Notes"', "press #1000"]
