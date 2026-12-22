from __future__ import annotations

import pytest

from runtime import roundpicture
from runtime.binding import Binding
from runtime.picturebudget import take_context
from runtime.pictureencoding import BEFORE_A_MENU, BEHIND_A_MENU
from runtime.snapshot import Element, Snapshot
from tests.vision.test_session_marking import (CLICK, MarkSession, World, clean_looking as clean_looking, decoded,
                                               make_snapshot, peak_contrast)

MENU = "menu #1 300 200"
INSERT = Element(1, "AXMenuItem", "menuitem", "Insert above", handle="insert")


def open_menu(window: str = "board") -> Snapshot:
    """What is read while a menu is open: its items, and only the bare window under it."""
    return Snapshot(make_snapshot().app, "Board", [INSERT], binding=Binding(window), context_menu=True,
                    scope="context menu")


def turns_of(replies: list[str], *reads: Snapshot, first: Snapshot | None = None) -> tuple[MarkSession, list[dict]]:
    """The turns of a request whose first line changes what is read from then on."""
    world = World()
    world.snapshot = first or world.snapshot
    session = MarkSession(world, replies)
    session.ex.after = [lambda: world.upcoming.extend(reads)]
    session.handle("insert a row", "en")

    return session, session.planner.turns


def test_the_turn_with_an_open_menu_is_given_the_picture_its_place_was_named_on_with_the_place_marked() -> None:
    session, turns = turns_of([MENU, "press #1", "done"], open_menu(), open_menu())
    before, *_ = session.picture_request.taken

    assert turns[0]["picture"] == before.data_url
    assert peak_contrast(decoded(turns[1]["picture"]), CLICK) > 80 > 40 > peak_contrast(decoded(before.data_url), CLICK)
    assert turns[1]["notes"][-1] == BEHIND_A_MENU


def test_a_menu_opened_by_its_name_over_a_drawn_surface_brings_the_last_picture_of_it_at_every_level() -> None:
    _, turns = turns_of(["press #2", "press #1", "done"], open_menu(), open_menu())

    assert [turn["picture"] for turn in turns[1:]] == [turns[0]["picture"]] * 2
    assert [turn["notes"][-1] for turn in turns[1:]] == [BEFORE_A_MENU] * 2


def test_a_menu_opened_by_its_name_in_a_window_whose_controls_are_listed_comes_without_a_picture() -> None:
    listed = make_snapshot()
    listed.elements = listed.elements[1:]

    _, turns = turns_of(["press #2", "done"], open_menu(), first=listed)

    assert turns[0]["picture"] is not None and turns[1]["picture"] is None


def test_a_turn_with_neither_a_picture_nor_a_menu_forgets_the_picture_sent_before_it() -> None:
    session, _ = turns_of([MENU, "done"], open_menu())
    pictures = session.picture_request
    pictures.last_sent = (pictures.taken[0], take_context(make_snapshot()))
    assert roundpicture.behind_menu(pictures, open_menu()) is not None

    roundpicture.behind_menu(pictures, make_snapshot())

    assert roundpicture.behind_menu(pictures, open_menu()) is None


def test_a_menu_of_another_window_never_brings_the_picture_of_this_one() -> None:
    _, turns = turns_of([MENU, "done"], open_menu("another"))

    assert turns[1]["picture"] is None


def test_the_picture_behind_a_menu_is_not_given_once_the_person_turns_looking_off(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    session = MarkSession(world, [MENU, "done"])
    session.ex.after = [lambda: (world.upcoming.append(open_menu()), monkeypatch.setenv("AIRFLOW_LOOK", "0"))]

    session.handle("insert a row", "en")

    assert session.planner.turns[1]["picture"] is None


def test_the_picture_after_the_menu_closed_is_a_new_one() -> None:
    session, turns = turns_of([MENU, "key escape", "done"], open_menu(), make_snapshot())

    assert BEHIND_A_MENU not in turns[2]["notes"]
    assert turns[2]["picture"] == session.picture_request.taken[-1].data_url
