from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.longtask import AutomaticTurns
from runtime.planner import Call
from runtime.progress.roundtrip import GO_ELSEWHERE, GOING_ROUND
from runtime.request import user_message
from tests.support.longtask_fakes import BoardSession

MENU, DIALOG, ADD = "press #1", "press #3", "press #2"
PAGE = ("Responder actions", "Add Responders")
OPENED = {0: PAGE, 1: (*PAGE, "Renotify"), 2: ("Cancel", "Message", "Send")}
ROUND = (MENU, DIALOG, "press #1")
MOST_TURNS = 30


class Circling:
    """A planner that opens the same menu and dialog again and again until its request tells it not to."""

    cloud = sees_content = True

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        self.requests.append(user_message(lang, transcript, snap, history, notes=notes, values=True))
        self.last = Call(provider="fake", model="fake")
        turn = len(self.requests) - 1
        is_on_the_page = snap.elements[1].label == PAGE[1]
        if turn >= MOST_TURNS or "Paged" in snap.texts:
            yield from parse("done")
        elif GO_ELSEWHERE in self.requests[-1] and is_on_the_page:
            yield from parse(ADD)
        else:
            yield from parse(ROUND[turn % len(ROUND)])


class IncidentPage(BoardSession):
    """A page whose age and clock are redrawn all the time, so that some reads miss them."""

    reads = 0

    def _read_front(self, heard: object) -> Snapshot:
        self.reads += 1
        ran = self.ex.ran
        names = OPENED[len(ran) % len(ROUND)]
        texts = ["Declined", *(["4 min ago"] if self.reads % 5 else []), *([f"09:00:{self.reads:02} UTC"] if self.reads % 3 else [])]
        elements = [Element(index, "AXButton", "button", name, frame=[90.0 * index, 90.0, 80.0, 30.0], handle=name)
                    for index, name in enumerate(names, start=1)]

        return Snapshot({"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}, "Incident", elements,
                        texts=[*texts, "Paged"] if ADD in ran else texts)


def _session() -> IncidentPage:
    session = IncidentPage(Circling())
    session.ex.confirmer, session.ex.review = "direct", SimpleNamespace(allows=lambda action, snapshot: True)

    return session


def test_a_task_that_goes_in_circles_is_told_after_the_command_to_leave_them_and_does() -> None:
    session = _session()

    report = session.handle("page the backup", "en", max_rounds=AutomaticTurns(MOST_TURNS))

    told = [request for request in session.brain.requests if GO_ELSEWHERE in request]
    assert report.finished and session.ex.ran.count(ADD) == 1
    assert session.ex.ran.count(DIALOG) == 3
    assert all(request.index(GO_ELSEWHERE) > request.index("Command (the only user request)") for request in told)


def test_a_request_that_goes_in_no_circles_is_not_told_to_leave_them() -> None:
    a_page = f'Page text of "Forum":\n{GOING_ROUND}'

    assert GO_ELSEWHERE not in user_message("en", "page the backup", None, [], notes=[a_page])
