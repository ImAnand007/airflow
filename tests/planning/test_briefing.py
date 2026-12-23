from __future__ import annotations

import pytest

from runtime.briefing import TURNS_WITH_MENUS, Briefing, told
from runtime.longtask import WAITED
from runtime.progress.cycles import CYCLE
from runtime.progress.messages import NO_EFFECT, TEXT_CHANGED, UNKNOWN, WINDOW_CHANGED
from runtime.snapshot import Element, Snapshot
from runtime.watchadvice import WatchNote

WORKED, FAILED = ["key up", TEXT_CHANGED], ["key up", TEXT_CHANGED, "key up", NO_EFFECT]


def _screen(app: str = "com.example.board") -> Snapshot:
    return Snapshot({"bundle_id": app}, elements=[Element(1, "AXButton", "button", "Move"),
                                                  Element(2, "AXMenuItem", "menu", "File > New")])


def _kinds(briefing: Briefing, history: list[str], app: str = "com.example.board") -> list[str]:
    return [element.kind for element in briefing.screen(_screen(app), history).elements]


def test_the_menu_bar_is_listed_until_the_steps_in_an_app_work() -> None:
    briefing = Briefing()

    listed = [_kinds(briefing, WORKED) for _ in range(TURNS_WITH_MENUS + 1)]
    listed.append(_kinds(briefing, [*WORKED, "look   -> a picture is attached to this turn"]))

    assert listed == [["button", "menu"]] * TURNS_WITH_MENUS + [["button"]] * 2


def test_another_app_or_a_step_without_effect_lists_the_menu_bar_again() -> None:
    briefing = Briefing()
    for _ in range(TURNS_WITH_MENUS + 1):
        briefing.screen(_screen(), WORKED)

    assert _kinds(briefing, FAILED) == ["button", "menu"]
    for _ in range(TURNS_WITH_MENUS):
        briefing.screen(_screen(), WORKED)
    assert _kinds(briefing, WORKED, "com.example.notes") == ["button", "menu"]


def test_a_menu_item_the_request_names_stays_listed_after_the_menu_bar_is_left_out() -> None:
    briefing = Briefing("write the title and then export it as a pdf")
    screen = _screen()
    screen.elements.append(Element(3, "AXMenuItem", "menu", "File > Export as PDF…"))

    listed = [briefing.screen(screen, WORKED) for _ in range(TURNS_WITH_MENUS + 1)][-1]

    assert [element.label for element in listed.elements] == ["Move", "File > Export as PDF…"]


def test_only_the_last_step_keeps_the_word_that_the_screen_changed() -> None:
    history = ["key left", TEXT_CHANGED, "key up", NO_EFFECT, "press #1", WINDOW_CHANGED]

    assert told(history) == ["key left", "key up", NO_EFFECT, "press #1", WINDOW_CHANGED]
    assert told([*history, "wait"])[-2:] == ["press #1", "wait"]


def test_a_change_that_arrives_late_replaces_what_was_said_of_its_step_before() -> None:
    history = ["press #3", UNKNOWN, WAITED.format(n=1), TEXT_CHANGED, "press #2", NO_EFFECT, WAITED.format(n=1)]

    assert told(history) == ["press #3", "wait", "press #2", NO_EFFECT, WAITED.format(n=1)]


def test_a_wait_after_a_step_that_worked_does_not_say_that_nothing_is_new() -> None:
    assert told(["press #3", TEXT_CHANGED, WAITED.format(n=1)]) == ["press #3", "wait"]
    assert told(["press #3", TEXT_CHANGED, WAITED.format(n=4)]) == ["press #3", WAITED.format(n=4)]


BROWSER = "com.google.Chrome"
PAGE_BUTTON = Element(1, "AXButton", "button", "Buy", in_web=True)
BAR = [Element(2, "AXButton", "button", "Reload this page"), Element(3, "AXTextField", "textfield", "Address"),
       Element(4, "AXButton", "button", "Share"), Element(5, "AXRadioButton", "tab", "Mail"),
       Element(6, "AXMenuItem", "menu", "File > New Tab", shortcut="cmd+t")]


def _page(*more: Element, **state: object) -> Snapshot:
    return Snapshot({"bundle_id": BROWSER}, elements=[PAGE_BUTTON, *BAR, *more], **state)


def _after_the_first_pages(request: str = "buy the red one") -> Briefing:
    briefing = Briefing(request)
    for _ in range(TURNS_WITH_MENUS):
        assert len(briefing.screen(_page(), WORKED).elements) == len(BAR) + 1

    return briefing


def _told(briefing: Briefing, page: Snapshot, history: list[str]) -> list[str]:
    return [element.label for element in briefing.screen(page, history).elements]


def test_the_bar_and_the_menus_of_a_browser_are_told_with_its_first_pages_only() -> None:
    briefing = _after_the_first_pages()

    assert _told(briefing, _page(), WORKED) == ["Buy", "Reload this page", "Mail"]
    assert _told(briefing, _page(), ['press button "Buy"']) == ["Buy", "Reload this page", "Mail"]


@pytest.mark.parametrize("label", ["Recargar esta página", "Volver a cargar esta página", "Reload", "Refresh"])
def test_the_button_that_loads_the_page_again_stays_told_in_spanish_and_in_english(label: str) -> None:
    briefing, page = Briefing("buy the red one"), _page(Element(9, "AXButton", "button", label))

    listed = [_told(briefing, page, WORKED) for _ in range(TURNS_WITH_MENUS + 1)][-1]

    assert label in listed and "Share" not in listed


@pytest.mark.parametrize("trouble", [
    NO_EFFECT, 'press button "Share"   -> failed: its control is not on the screen', CYCLE.format(width=2, count=3)])
def test_after_a_step_that_came_to_nothing_all_of_the_browser_is_told(trouble: str) -> None:
    assert len(_told(_after_the_first_pages(), _page(), [trouble])) == len(BAR) + 1


def test_an_app_the_task_comes_back_to_from_a_page_lists_its_menus_again() -> None:
    briefing = Briefing("copy the price into the note")
    for _ in range(TURNS_WITH_MENUS + 1):
        briefing.screen(_screen(), WORKED)
    briefing.screen(_page(), WORKED)

    listed = [_kinds(briefing, WORKED) for _ in range(TURNS_WITH_MENUS + 1)]

    assert listed == [["button", "menu"]] * TURNS_WITH_MENUS + [["button"]]


def test_a_turn_told_what_to_do_in_its_wait_is_told_all_of_the_browser() -> None:
    briefing = _after_the_first_pages()
    advised, only_waits = WatchNote("On watch for 40 s.", "Load the page again."), WatchNote("On watch for 9 s.", "")

    assert "Share" in [element.label for element in briefing.screen(_page(), WORKED, [advised]).elements]
    assert "Share" not in [element.label for element in briefing.screen(_page(), WORKED, [only_waits]).elements]


def test_a_dialog_or_a_menu_that_is_open_brings_all_of_the_browser_back() -> None:
    briefing = _after_the_first_pages()

    assert "Share" in _told(briefing, _page(dialog="dialog"), WORKED)
    assert "Share" in _told(briefing, _page(context_menu=True), WORKED)


def test_what_is_new_in_the_bar_has_the_keyboard_or_is_named_stays_told() -> None:
    allow = Element(7, "AXButton", "button", "Allow")
    typed_in = Element(8, "AXTextField", "textfield", "Address", focused=True)

    assert _told(_after_the_first_pages("share this page"), _page(allow, typed_in), WORKED) == [
        "Buy", "Reload this page", "Share", "Mail", "Allow", "Address"]


def test_the_controls_of_an_app_that_shows_a_page_in_its_window_are_always_told() -> None:
    briefing = Briefing("answer the mail")
    mail = Snapshot({"bundle_id": "com.example.mail"}, elements=[PAGE_BUTTON, *BAR])

    for _ in range(TURNS_WITH_MENUS + 1):
        told_labels = _told(briefing, mail, WORKED)

    assert "Share" in told_labels
