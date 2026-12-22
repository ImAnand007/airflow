from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.perception.targets import match_destination
from runtime.snapshot import Element, Snapshot

FRAME = (0.0, 0.0, 800.0, 600.0)
DOCUMENT = Element(8, "AXTextArea", "textarea", "Document", value="Due on Friday", handle="document",
                   frame=[40.0, 80.0, 600.0, 400.0], in_web=True, focused=True)


CANVAS = Element(1, "AXImage", "canvas", "drawing", frame=[0.0, 0.0, 600.0, 400.0], handle="canvas", in_web=True)


def _screen(document: Element) -> Snapshot:
    return Snapshot({"pid": 1, "bundle_id": "app"}, window="Editor", elements=[document],
                    binding=Binding("window"))


@pytest.mark.parametrize("line", ["press #1 20 140", "open #1 20 140", "menu #1 20 140"])
def test_a_click_of_any_button_on_a_point_goes_on_after_the_page_reports_a_change_elsewhere(line: str) -> None:
    before, moved = _screen(CANVAS), _screen(replace(CANVAS, frame=[0.0, 40.0, 600.0, 400.0]))

    assert match_destination(parse_line(line), before, _screen(replace(CANVAS)), FRAME)
    assert not match_destination(parse_line(line), before, moved, FRAME)


@pytest.mark.parametrize("line", ['focus #8', 'select_text #8 "Friday"', 'select_text "Friday"'])
def test_a_text_that_is_still_the_same_can_be_used_after_the_page_draws(line: str) -> None:
    assert match_destination(parse_line(line), _screen(DOCUMENT), _screen(replace(DOCUMENT)), FRAME)


@pytest.mark.parametrize("line", ['focus #8', 'select_text #8 "Friday"', 'select_text "Friday"'])
@pytest.mark.parametrize("change", [{"value": "Due on Monday"}, {"handle": "another"}, {"focused": False}])
def test_a_text_that_changed_is_never_used(line: str, change: dict[str, object]) -> None:
    assert not match_destination(parse_line(line), _screen(DOCUMENT), _screen(replace(DOCUMENT, **change)), FRAME)
