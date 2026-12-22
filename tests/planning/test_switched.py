from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest

from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import Result
from runtime.historyprivacy import safe_controls_line
from runtime.progress.switches import switched
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from tests.support.progress_fakes import Replay

ALL, BOLD = "key cmd+a", "key cmd+b"
TURNED_ON = f'{BOLD}   -> switched: checkbox "Bold" is now on'
TURNED_OFF = f'{BOLD}   -> switched: checkbox "Bold" is now off'


class Document(Replay):
    """A text whose format key makes all of it bold, and takes it off only once all of it is."""

    def __init__(self, bold: Sequence[bool], replies: list[str]) -> None:
        super().__init__([["Report"]], replies)
        self.bold = list(bold)
        self.run_line, self.ex.run = self.ex.run, self.run

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        if action.line() == BOLD:
            self.bold = [not all(self.bold)] * len(self.bold)

        return self.run_line(action, snapshot, language)

    def _read_front(self, heard: object) -> Snapshot:
        elements = [Element(1, "AXTextArea", "textarea", "Text", focused=True, handle="text"),
                    Element(2, "AXCheckBox", "checkbox", "Bold", selected=all(self.bold), handle="bold")]

        return Snapshot(app={"bundle_id": "test", "pid": 1}, elements=elements, binding=Binding("report"),
                        texts=[f"Saved {self.ex.lines.count(BOLD)} times"])


def test_a_format_key_is_told_with_the_state_it_left_its_control_in() -> None:
    session = Document([False, False], [f"{ALL}\n{BOLD}\nlook", "done"])

    report = session.handle("make all the text bold", "en")

    assert any(line.startswith(BOLD) and line.endswith('switched: checkbox "Bold" is now on')
               for line in session.brain.histories[1])
    assert report.finished and session.bold == [True, True]


def test_a_bold_that_a_first_press_took_off_can_be_put_back() -> None:
    session = Document([True, True], [f"{ALL}\n{BOLD}\nlook", f"{ALL}\n{BOLD}\nlook", "done"])

    report = session.handle("make all the text bold", "en")

    assert any(line.endswith('"Bold" is now off') for line in session.brain.histories[1])
    assert report.finished and session.bold == [True, True]


@pytest.mark.parametrize("replies", [[f"{ALL}\n{BOLD}\nlook"] * 2, [f"{ALL}\n{BOLD}\n{BOLD}\nlook"]])
def test_the_bold_of_a_text_that_has_it_in_part_can_be_removed_with_two_presses(replies: list[str]) -> None:
    session = Document([True, False], [*replies, "done"])

    report = session.handle("remove the bold from all the text", "en")

    assert session.ex.lines.count(BOLD) == 2
    assert report.finished and session.bold == [False, False]


def screen(*elements: Element, app: str = "org.example.editor") -> Snapshot:
    return Snapshot({"bundle_id": app, "pid": 7}, elements=list(elements))


def checkbox(identifier: int, label: str, *, is_on: bool) -> Element:
    return Element(identifier, "AXCheckBox", "checkbox", label, selected=is_on, handle=identifier)


def test_a_control_that_shows_its_state_after_the_rest_of_what_the_key_did_is_told_too() -> None:
    history: list[str] = []
    progress = Progress(Report(lang="en", transcript="make it bold"), history, None)
    off, on = checkbox(1, "Bold", is_on=False), checkbox(1, "Bold", is_on=True)
    before, saving = screen(off), replace(screen(off), texts=["Saving"])
    progress.observe(before)
    history.append(BOLD)
    progress.applied(parse_line(BOLD), before, entry=0)

    progress.observe(saving)
    progress.observe(replace(saving, elements=[on]))
    progress.observe(replace(saving, elements=[on]))

    assert history[0] == f'{BOLD}   -> brought up: Saving   -> switched: checkbox "Bold" is now on'


def test_only_the_controls_that_changed_are_told() -> None:
    before = screen(checkbox(1, "Bold", is_on=False), checkbox(2, "Italic", is_on=True))
    after = screen(checkbox(1, "Bold", is_on=True), checkbox(2, "Italic", is_on=True), checkbox(3, "New", is_on=True))

    assert switched(before, after) == ('checkbox "Bold" is now on',)


def test_two_controls_of_one_name_and_those_of_another_app_are_not_told() -> None:
    off, on = checkbox(1, "Bold", is_on=False), checkbox(1, "Bold", is_on=True)
    twin = checkbox(2, "Bold", is_on=False)

    assert switched(screen(off, twin), screen(on, twin)) == ()
    assert switched(screen(off), screen(on, app="org.example.other")) == ()


def test_a_planner_that_only_sees_controls_is_not_told_the_name() -> None:
    assert safe_controls_line(TURNED_ON) == safe_controls_line(TURNED_OFF) == safe_controls_line(BOLD)
