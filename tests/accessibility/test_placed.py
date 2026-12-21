from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import treediff
from runtime.axtree import capture, quote_field
from runtime.longtask import signature
from runtime.placed import HEADER, MOST_MARKS, Mark, mark_lines, marks
from runtime.privacy import has_sensitive_content
from runtime.snapshot import Projection, Snapshot
from tests.support.axfakes import CountingAX, FakeReader

WINDOW = [100.0, 50.0, 800.0, 600.0]
SECURE = frozenset({"AXSecureTextField"})
APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 7}
PLANNER = Projection(values=True)


def text(value: str, x: float, y: float) -> dict:
    return {"role": "AXStaticText", "value": value, "frame": [x, y, 20.0, 20.0], "in_web": True}


def group(*children: dict, **attributes: object) -> dict:
    return {"role": "AXGroup", "frame": [100.0, 50.0, 100.0, 100.0], "in_web": True, "children": list(children),
            **attributes}


def tile(label: str, x: float, y: float, role: str = "AXImage", **attributes: object) -> dict:
    return {"role": role, "description": label, "frame": [x, y, 50.0, 50.0], "in_web": True, **attributes}


def page(*children: dict, **attributes: object) -> dict:
    web = {"role": "AXWebArea", "frame": WINDOW, "children": list(children)}

    return {"role": "AXWindow", "frame": WINDOW, "children": [web], **attributes}


def shown(tree: dict) -> list[str]:
    return list(mark_lines(marks(tree, SECURE), quote_field))[1:]


def test_repeated_texts_of_a_board_are_all_listed_row_by_row_with_their_place() -> None:
    places = (("4", 390, 190), ("2", 290, 90), ("2", 190, 191), ("2", 490, 90))
    board = [group(text(value, x, y)) for value, x, y in places]

    assert shown(page(*board)) == ['at y 50: "2" x 200 | "2" x 400', 'at y 150: "2" x 100 | "4" x 300']


def test_named_tiles_are_listed_by_their_name_and_not_by_the_text_inside() -> None:
    tiles = [tile(f"{letter}, absent", 100 + 60 * index, 100, "AXGroup", children=[text(letter, 110 + 60 * index, 110)])
             for index, letter in enumerate("CRAN")]

    assert shown(page(*tiles)) == [
        'at y 75: "C, absent" x 25 | "R, absent" x 85 | "A, absent" x 145 | "N, absent" x 205']


@pytest.mark.parametrize("nodes", [
    [tile("A photograph", 100, 100), tile("Another", 200, 100)],
    [tile(f"Picture {index}", 100, 100 + index, frame=[100, 100, 400, 300]) for index in range(5)],
    [group(text("Press", 100, 100), text("x", 140, 100), text("to leave", 160, 100)), group(text("7", 300, 300))],
    [group(text("|", 100, 100)), group(text("-", 200, 100))],
    [{"role": "AXButton", "title": "7", "in_web": True, "children": [text(digit, 100, 100)]} for digit in "789"],
    [{"role": "AXLink", "title": "7", "in_web": True, "children": [text(digit, 100, 100)]} for digit in "789"],
    [group(text("1", 100, 100)), {"role": "AXSecureTextField", "in_web": True, "children": [text("2", 200, 100)]}],
    [group(text("1", 100, 100)), {**text("2", 200, 100), "offscreen": True}],
])
def test_prose_controls_pictures_and_hidden_content_are_not_marks(nodes: list[dict]) -> None:
    assert marks(page(*nodes), SECURE) == ()


def test_only_a_page_in_a_window_has_marks() -> None:
    native = group(text("1", 100, 100), text("2", 200, 100))
    for node in (native, *native["children"]):
        node.pop("in_web")

    assert marks(page(native), SECURE) == ()
    assert marks(page(group(text("1", 100, 100), text("2", 200, 100)), role="AXSheet"), SECURE) == ()


def test_a_page_of_many_short_texts_is_bounded() -> None:
    cells = [group(text("1", 100 + 25 * (index % 20), 60 + 25 * (index // 20))) for index in range(400)]

    assert len(marks(page(*cells), SECURE)) == MOST_MARKS


def test_the_planner_reads_the_places_and_the_other_forms_do_not() -> None:
    snapshot = Snapshot(APP, "Page", placed=(Mark('2"', 10, 20, 20), Mark("4", 60, 20, 20)))
    line = 'at y 20: "2\\"" x 10 | "4" x 60'

    assert f"{HEADER}\n{line}" in snapshot.render(PLANNER)
    assert HEADER not in snapshot.render(replace(PLANNER, private=True)) + snapshot.render(Projection())
    assert HEADER not in Snapshot(APP, "Page").render(PLANNER)


def test_a_mark_that_only_moved_is_a_change_of_the_screen() -> None:
    before = Snapshot(APP, "Page", texts=["2"], placed=(Mark("2", 10, 20, 20), Mark("2", 60, 20, 20)))
    after = replace(before, placed=(Mark("2", 10, 20, 20), Mark("2", 110, 20, 20)))
    gone = replace(before, placed=())

    assert signature(before) != signature(after)
    assert 'at y 20: "2" x 10 | "2" x 110' in treediff.render(treediff.diff(before, after), after)
    assert "no short texts or tiles at a place any more" in treediff.render(treediff.diff(before, gone), gone)
    assert treediff.render(treediff.diff(before, before), before).startswith("Nothing changed")


def test_a_sensitive_name_of_a_tile_makes_the_screen_sensitive() -> None:
    assert has_sensitive_content(Snapshot(APP, "Page", placed=(Mark("password", 10, 20, 20),)))


def test_a_read_of_a_page_carries_its_marks() -> None:
    nodes = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXTitle": "Page", "AXFrame": [0, 0, 1200, 800], "AXChildren": ["web"]},
        "web": {"AXRole": "AXWebArea", "AXFrame": [0, 50, 1200, 750], "AXURL": "https://example.org/",
                "AXChildren": ["left", "right"]},
        "left": {"AXRole": "AXGroup", "AXFrame": [100, 100, 100, 100], "AXChildren": ["first"]},
        "right": {"AXRole": "AXGroup", "AXFrame": [300, 100, 100, 100], "AXChildren": ["second"]},
        "first": {"AXRole": "AXStaticText", "AXValue": "2", "AXFrame": [140, 140, 20, 20]},
        "second": {"AXRole": "AXStaticText", "AXValue": "2", "AXFrame": [340, 140, 20, 20]},
    }

    snapshot = capture(FakeReader(CountingAX(nodes)), menus=False)

    assert snapshot.texts == ["2"]
    assert [(mark.text, mark.x, mark.y) for mark in snapshot.placed] == [("2", 150, 150), ("2", 350, 150)]
