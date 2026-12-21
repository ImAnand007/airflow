from __future__ import annotations

from runtime.briefing import TURNS_WITH_MENUS, Briefing, told
from runtime.progress.messages import NO_EFFECT, TEXT_CHANGED, WINDOW_CHANGED
from runtime.snapshot import Element, Snapshot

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


def test_only_the_last_step_keeps_the_word_that_the_screen_changed() -> None:
    history = ["key left", TEXT_CHANGED, "key up", NO_EFFECT, "press #1", WINDOW_CHANGED]

    assert told(history) == ["key left", "key up", NO_EFFECT, "press #1", WINDOW_CHANGED]
    assert told([*history, "wait"])[-2:] == ["press #1", "wait"]
