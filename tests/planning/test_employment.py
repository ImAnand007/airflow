from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.answerlanguage import phrases
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Element, Snapshot
from runtime.planner import BrainError
from runtime.safety import StopFlag
from runtime.session import Report, Session


@pytest.mark.parametrize("language, question, row", [
    ("es", "¿En dónde trabajo?", "Current company: Nube Azul"),
    ("en", "What is my city?", "Ciudad: Nube Azul"),
    ("es", "¿Cuál es mi usuario?", "User name: Nube Azul"),
])
def test_a_field_can_be_read_in_another_language(language: str, question: str, row: str) -> None:
    request = AnswerRequest(question, language)
    screen = Snapshot(app={}, texts=[row])

    assert request.answer("ignored", screen, TurnEvidence([], False, True)) == "Nube Azul"
    assert request.needs_planner() and not request.allows(Action("press", 1), screen)


@pytest.mark.parametrize("rows", [
    [], ["Engineer at Nube Azul", "2021 - 2022"], ["Former engineer at Nube Azul"],
    ["Nube Azul · Full-time", "2021 - 2022"],
    ["Nube Azul", "People you may know"], ["Current company: Nube Azul", "Current company: Other"],
])
def test_unrelated_or_ambiguous_names_do_not_prove_current_employment(rows: list[str]) -> None:
    screen = Snapshot(app={}, window="LinkedIn", texts=rows, elements=[
        Element(1, "AXRow", "row", "Current company: Nube Azul", offscreen=True),
        Element(2, "AXTextField", "securefield", "Current company: Nube Azul", secure=True),
        Element(3, "AXTextField", "textfield", "Current company:", value="Nube Azul"),
    ])
    request = AnswerRequest("Where do I work?", "en")

    assert request.answer("Nube Azul", screen, TurnEvidence([], False, False)) == phrases("en").no_evidence


class QuietSession(Session):
    def _write(self, report: Report) -> None:
        self.report = report


class Interrupted:
    dry_run = True
    last = None

    def __init__(self, cancel: bool) -> None:
        self.stop = StopFlag()
        self.cancel = cancel

    def plan(self, language: str, command: str, screen: Snapshot, history: list[str]) -> Iterator[Action]:
        """Retire the request before its first action."""
        if self.cancel:
            self.stop.set()

        raise BrainError("The active account changed")


@pytest.mark.parametrize("cancel", [True, False])
def test_cancellation_is_distinct_from_a_real_account_change(cancel: bool) -> None:
    planner = Interrupted(cancel)
    session = QuietSession(planner, planner, None)

    report = session.handle("Test", "en", first_snap=Snapshot(app={}))

    assert report.stopped == cancel
    assert report.error == ("" if cancel else "The active account changed")


def test_an_explicit_employer_is_answered_before_asking_a_planner() -> None:
    planner = Interrupted(False)
    session = QuietSession(planner, planner, None)
    screen = Snapshot(app={}, texts=["Current company: Nube Azul"])

    report = session.handle("¿En dónde trabajo?", "es", first_snap=screen)

    assert report.finished and not report.error and "Nube Azul" in report.answer


class PageSession(QuietSession):
    page = "Current company: Nube Azul"
    reads = 0

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        self.reads += 1
        return "", [self.page]


def test_missing_headline_triggers_one_page_read_before_planning() -> None:
    planner = Interrupted(False)
    session = PageSession(planner, planner, None)
    screen = Snapshot(app={}, window="LinkedIn")

    report = session.handle("¿En dónde trabajo?", "es", first_snap=screen)

    assert report.finished and "Nube Azul" in report.answer and session.reads == 1


def test_no_employer_in_a_profile_gives_a_specific_answer_without_an_account() -> None:
    planner = Interrupted(False)
    session = PageSession(planner, planner, None)
    session.page = "Experience\nNube Azul · Full-time\n2020 - 2022"

    report = session.handle("¿Dónde trabajo?", "es", first_snap=Snapshot(app={}, window="LinkedIn"))

    assert report.finished and not report.error
    assert report.answer == phrases("es").no_evidence


def test_a_scoped_window_never_reads_the_underlying_page() -> None:
    planner = Interrupted(False)
    session = PageSession(planner, planner, None)

    report = session.handle("Where do I work?", "en", first_snap=Snapshot(app={}, scope="dialog"))

    assert report.finished and session.reads == 0 and "Nube Azul" not in report.answer
