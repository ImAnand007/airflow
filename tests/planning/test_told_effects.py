from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.historyprivacy import safe_controls_line
from runtime.progress.effectmark import MAX_NEWS_CHARACTERS
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
SUMMARY = Element(1, "AXCheckBox", "checkbox", "Weekly summary", handle="summary")
BACK = Element(2, "AXButton", "button", "Back", handle="back")


def screen(*elements: Element, texts: tuple[str, ...] = (), **app: object) -> Snapshot:
    return Snapshot({**APP, **app}, "Files", list(elements), texts=list(texts))


def told(line: str, before: Snapshot, after: Snapshot) -> str:
    """The history entry of a line that ran on `before`, once `after` was read."""
    history: list[str] = []
    progress = Progress(Report(lang="en", transcript="move the ticket"), history, None)
    progress.observe(before)
    history.append(line)
    progress.applied(parse_line(line), before, entry=0)
    progress.observe(after)

    return history[0]


def test_a_control_that_holds_a_state_says_the_one_it_was_left_in() -> None:
    on = replace(SUMMARY, selected=True)

    assert told("press #1", screen(SUMMARY, BACK), screen(on, BACK)) == "press #1   -> now on"
    assert told("press #1", screen(on, BACK), screen(SUMMARY, BACK)) == "press #1   -> now off"


def test_a_tab_says_that_it_is_on_and_what_it_shows() -> None:
    tab = Element(1, "AXRadioButton", "radio", "Privacy", handle="tab")
    lock = Element(3, "AXPopUpButton", "popup", "Lock after", handle="lock")

    assert told("press #1", screen(tab, BACK), screen(replace(tab, selected=True), BACK, lock)) == (
        'press #1   -> now on   -> brought up: popup "Lock after"')


def test_a_step_says_what_it_brought_up() -> None:
    row = Element(3, "AXRow", "row", "ticket.pdf", handle="row")
    after = screen(BACK, row, texts=("Path", "Travel\n folder"))

    assert told("open #1", screen(SUMMARY, BACK, texts=("Path",)), after) == (
        'open #1   -> brought up: row "ticket.pdf", Travel folder')


def test_what_a_step_brought_up_is_kept_short() -> None:
    entry = told("press #2", screen(BACK), screen(BACK, texts=tuple(f"paragraph {number} " * 9 for number in range(9))))

    assert len(entry) <= len("press #2   -> brought up: ") + MAX_NEWS_CHARACTERS


@pytest.mark.parametrize("line", ["scroll down", 'type #2 "hello"', 'open_app "Board"'])
def test_lines_whose_effect_is_the_screen_itself_say_nothing(line: str) -> None:
    assert told(line, screen(BACK), screen(BACK, texts=("More",))) == line


def test_a_password_field_is_not_told() -> None:
    secret = Element(3, "AXTextField", "textfield", "hunter2", handle="secret", secure=True)

    assert "hunter2" not in told("press #2", screen(BACK), screen(BACK, secret, texts=("Sign in",)))


def test_a_planner_that_only_sees_controls_is_not_told() -> None:
    assert safe_controls_line('press #2   -> brought up: row "ticket.pdf"') == "press #2"
