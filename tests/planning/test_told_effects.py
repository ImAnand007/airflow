from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.historyprivacy import safe_controls_line
from runtime.progress.effectmark import CHOSEN, CLOSED, MAX_NEWS_CHARACTERS, NO_EFFECT_MARK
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


def test_a_clock_that_ticks_is_not_what_a_step_brought_up() -> None:
    before, after = screen(BACK, texts=("18:58:40", "Opens at 9:01:06 AM")), screen(BACK, texts=("18:58:42", "Saved"))

    assert told("press #2", before, after) == "press #2   -> brought up: Saved"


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


RENAME = Element(9, "AXMenuItem", "menuitem", "Rename", handle="rename")
MENU = replace(screen(RENAME), context_menu=True)


def told_after_a_menu(line: str, after: Snapshot) -> str:
    """The history entry of a line that ran on the menu a line before it opened over the window."""
    history: list[str] = ["menu #2"]
    window = screen(SUMMARY, BACK, texts=("Path",))
    progress = Progress(Report(lang="en", transcript="rename the ticket"), history, None)
    progress.observe(window)
    progress.applied(parse_line("menu #2"), window, entry=0)
    progress.observe(MENU)
    history.append(line)
    progress.applied(parse_line(line), MENU, entry=len(history) - 1)
    progress.observe(after)

    return next(entry for entry in history if entry.startswith(line))


def test_a_menu_that_closes_does_not_bring_up_the_window_it_was_over() -> None:
    window = screen(SUMMARY, BACK, texts=("Path",))

    assert told_after_a_menu("key escape", window) == f"key escape   -> {CLOSED}"


def test_an_item_of_a_menu_is_told_as_chosen_with_what_is_new_since_before_the_menu() -> None:
    name = Element(3, "AXTextField", "textfield", "New name", handle="name")

    assert told_after_a_menu("press #9", screen(SUMMARY, BACK, name, texts=("Path",))) == (
        f'press #9   -> {CHOSEN}   -> brought up: textfield "New name"')


def test_an_item_that_opens_a_menu_of_its_own_is_not_told_as_chosen() -> None:
    more = replace(MENU, elements=[RENAME, replace(RENAME, id=10, label="Rename all", handle="all")])

    assert told_after_a_menu("press #9", more) == 'press #9   -> brought up: menuitem "Rename all"'


def test_the_time_that_a_clock_shows_is_not_what_a_step_brought_up() -> None:
    before = screen(BACK, texts=("Alerts", "18:58:32"))

    assert told("press #2", before, screen(BACK, texts=("Alerts", "18:58:34", "Saved"))) == (
        "press #2   -> brought up: Saved")
    assert told("press #2", replace(before, texts=["Alerts"]), screen(BACK, texts=("Alerts", "18:58:34", "Saved"))) == (
        "press #2   -> brought up: Saved")


def test_an_hour_that_a_step_brought_up_is_told() -> None:
    assert told("press #2", screen(BACK), screen(BACK, texts=("3:00 PM",))) == "press #2   -> brought up: 3:00 PM"


def test_an_hour_that_a_step_put_in_place_of_another_is_told() -> None:
    before, after = screen(BACK, texts=("Starts 3:00 PM",)), screen(BACK, texts=("Starts 4:30 PM", "Moved"))

    assert told("press #2", before, after) == "press #2   -> brought up: Starts 4:30 PM, Moved"


def test_a_clock_that_some_reads_miss_does_not_pass_for_an_effect() -> None:
    assert told("press #2", screen(BACK, texts=("Alerts", "18:58:32")), screen(BACK, texts=("Alerts",))) == (
        f"press #2{NO_EFFECT_MARK}")
