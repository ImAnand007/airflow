from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime.namedcontrol import action_for
from runtime.snapshot import Element, Snapshot

Described = tuple[str, str]


def _screen(controls: Sequence[Described], in_web: bool = True, **attributes: object) -> Snapshot:
    elements = [Element(number, "AXElement", kind, label, in_web=in_web, handle=number, enabled=True,
                        frame=[0, 20 * number, 100, 18], **attributes)
                for number, (kind, label) in enumerate(controls, start=1)]

    return Snapshot(app={"bundle_id": "com.apple.Safari", "name": "Safari"}, window="A page", elements=elements)


SCREEN = _screen([("button", "Share"), ("link", "Contact"), ("checkbox", "Safe search"), ("tab", "Images"),
                  ("button", "Delete"), ("popup", "Typeface"), ("button", "Compartir"), ("link", "Tips and tricks")])


@pytest.mark.parametrize(("text", "code", "line"), [
    ("click share", "en", "press #1"), ("could you please press the share button", "en", "press #1"),
    ("click on the contact link", "en", "press #2"), ("check safe search", "en", "press #3"),
    ("go to images", "en", "press #4"), ("open the typeface menu please", "en", "press #6"),
    ("share", "en", "press #1"), ("tocá el botón de compartir", "es", "press #7"),
    ("click tips and tricks", "en", "press #8"),
])
def test_a_control_whose_whole_name_was_said_is_pressed(text: str, code: str, line: str) -> None:
    action = action_for(text, code, SCREEN)

    assert action is not None and action.line() == line


@pytest.mark.parametrize("text", [
    "share it with ana", "click the red button", "archive images", "erase contact", "i saw the images yesterday",
    "contact", "safe search", "open safe search", "click", "",
])
def test_anything_but_the_whole_name_with_a_fitting_verb_is_for_a_model(text: str) -> None:
    assert action_for(text, "en", SCREEN) is None


def test_two_controls_with_the_name_or_one_that_cannot_be_worked_are_for_a_model() -> None:
    twice = _screen([("button", "Share"), ("button", "Share")])

    assert action_for("click share", "en", twice) is None
    assert action_for("click share", "en", _screen([("button", "Share")], offscreen=True)) is None
    assert action_for("check safe search", "en", _screen([("checkbox", "Safe search")], selected=True)) is None


RESULTS = _screen([("link", "Easy bread recipe"), ("link", "No knead bread, step by step"), ("button", "Share"),
                   ("button", "More results"), ("checkbox", "Safe search")])


@pytest.mark.parametrize(("text", "code", "line"), [
    ("open the step by step one", "en", "press #2"), ("open the one about easy bread", "en", "press #1"),
    ("abrí el que dice step by step", "es", "press #2"), ("press the second button", "en", "press #4"),
    ("click the last button", "en", "press #4"), ("tick the checkbox", "en", "press #5"),
])
def test_a_control_told_by_a_part_of_its_name_or_by_its_kind_is_pressed(text: str, code: str, line: str) -> None:
    action = action_for(text, code, RESULTS)

    assert action is not None and action.line() == line


@pytest.mark.parametrize("text", [
    "open the bread one", "open the more one", "press the button", "press the third button", "open the one about cakes",
])
def test_a_part_or_a_kind_that_fits_several_or_none_is_for_a_model(text: str) -> None:
    assert action_for(text, "en", RESULTS) is None


def test_an_item_of_a_list_of_an_app_is_opened_by_its_first_text() -> None:
    chats = _screen([("row", "Ana | 10:30 | see you"), ("row", "Juan | 9:12")], in_web=False)

    assert action_for("open ana's conversation", "en", chats).line() == "open #1"
    assert action_for("abrí el chat con Juan", "es", chats).line() == "open #2"
