from __future__ import annotations

import pytest

from runtime.snapshot import Element
from runtime.world.explore import MAX_VISITS
from tests.world.settings import TABS, Settings


def test_the_tabs_inside_each_tab_are_visited_and_every_level_is_left_as_it_was() -> None:
    app = Settings(TABS, "Power")

    effects = app.explore()

    assert app.ran == ["Display", "Layout", "Colors", "Sound", "Input", "Output", "Power"]
    assert effects['press tab "Display"'] == ('tab "Colors"', 'tab "Layout"', 'button "Calibrate"')
    assert effects['press tab "Layout"'] == ('button "Arrange"',)
    assert (app.shown, app.inner["Display"], app.inner["Sound"]) == ("Power", "Colors", "Output")


def test_the_tabs_inside_the_pane_that_was_open_are_visited_once_it_is_open_again() -> None:
    app = Settings(TABS, "Sound")

    effects = app.explore()

    assert effects['press tab "Input"'] == ('button "Gain"',)
    assert (app.shown, app.inner["Sound"]) == ("Sound", "Output")


def test_a_row_of_a_sidebar_opens_its_pane_and_its_name_is_not_kept() -> None:
    app = Settings(TABS, "Power", kind="row")

    effects = app.explore()

    assert effects['press tab "Layout"'] == ('button "Arrange"',) and effects['press tab "Input"'] == ('button "Gain"',)
    assert app.shown == "Power"
    assert not any(name in str(effects) for name in TABS)


def test_a_tab_of_several_panes_keeps_only_what_it_brings_up_in_all_of_them() -> None:
    panes = {"A": {}, "B": {"Main": "Join", "Options": "Shared"}, "C": {"Main": "Join", "Options": "Other"}}
    app = Settings(panes, "A", kind="row")

    effects = app.explore()

    assert app.ran == ["B", "Options", "Main", "C", "Options", "Main", "A"]
    assert effects == {'press tab "Main"': ('button "Join"',)}


@pytest.mark.parametrize("content", [Element(0, "", "row", "Ana | See you there"), Element(0, "", "cell", "Budget"),
                                     Element(0, "", "textarea", "Message"), Element(0, "", "canvas", "Drawing")])
def test_the_rows_of_a_sidebar_next_to_what_is_the_users_are_never_pressed(content: Element) -> None:
    app = Settings(TABS, "Power", kind="row")
    app.extra = [content]

    assert app.explore() == {}
    assert app.ran == []


def test_the_rows_around_a_page_are_never_pressed() -> None:
    app = Settings(TABS, "Power", kind="row")
    app.url = "https://example.com"

    assert app.explore() == {}


def test_a_row_of_several_texts_is_an_entry_and_not_a_section() -> None:
    app = Settings({**TABS, "Ana | See you there": {}}, "Power", kind="row")

    app.explore()

    assert "Ana | See you there" not in app.ran and "Sound" in app.ran


def test_no_row_is_pressed_when_the_selection_could_not_be_put_back() -> None:
    app = Settings(TABS, "Power", kind="row")
    app.extra = [Element(0, "", "row", "Second", region="sidebar", selected=True)]

    assert app.explore() == {}
    assert app.ran == []


def test_the_visits_of_every_level_share_one_limit_and_the_first_place_is_open_again() -> None:
    app = Settings({f"Pane {one}": {f"Tab {one} {two}": f"Go {one} {two}" for two in "abc"} for one in "ABCDEFGH"},
                   "Pane A")

    app.explore()

    returns = sum(label.endswith("a") for label in app.ran) + app.ran.count("Pane A")
    assert len(app.ran) - returns == MAX_VISITS
    assert app.shown == "Pane A"


def test_a_slow_app_is_left_as_it_was_within_the_time_of_a_tour() -> None:
    app = Settings(TABS, "Power")
    app.seconds_per_press = 3.0

    app.explore()

    assert app.shown == "Power" and app.inner["Display"] == "Colors"
    assert app.now <= 24


def test_a_tab_named_after_a_number_of_the_user_is_not_kept() -> None:
    app = Settings({"Home": {}, "Line 1155551234": {"Inbox": "Archive", "Sent": "Sort"}}, "Home")

    effects = app.explore()

    assert 'press tab "Sent"' in effects and "Line 1155551234" not in str(effects)
