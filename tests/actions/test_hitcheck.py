from __future__ import annotations

import pytest

from runtime import hitcheck
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, STALE, Executor
from runtime.safety import AllowAll
from tests.actions.test_glides import (
    FakeReader,
    RecordingInput,
    VirtualOverlay,
    isolated_state,
    snapshot,
)

__all__ = ["isolated_state"]


def row_element() -> Element:
    return Element(id=1, role="AXRow", kind="row", label="file.txt",
                   frame=[100.0, 100.0, 300.0, 20.0], handle="row")


def test_a_hit_on_a_child_element_verifies_its_row_target() -> None:
    row = row_element()
    reader = FakeReader({
        "row": {"AXRole": "AXRow", "AXTitle": "file.txt", "AXParent": "outline",
                "AXPosition": [100.0, 100.0], "AXSize": [300.0, 20.0]},
        "text": {"AXRole": "AXStaticText", "AXValue": "file.txt", "AXParent": "row"},
        "outline": {"AXRole": "AXOutline"},
    })
    reader.ax.hit = "text"

    assert hitcheck.hit_verifies(reader, row, 250.0, 110.0, snapshot(row)) is True
    assert hitcheck.still_hits_point(reader, row, 250.0, 110.0, snapshot(row)) is True


@pytest.mark.parametrize("role", ["AXStaticText", "AXTextField"])
def test_opening_a_row_whose_hit_is_its_child_text_clicks_it(role: str) -> None:
    row = row_element()
    reader = FakeReader({
        "row": {"AXRole": "AXRow", "AXTitle": "file.txt", "AXParent": "outline",
                "AXPosition": [100.0, 100.0], "AXSize": [300.0, 20.0]},
        "text": {"AXRole": role, "AXValue": "file.txt", "AXParent": "row"},
        "outline": {"AXRole": "AXOutline"},
    })
    reader.ax.hit = "text"
    recording = RecordingInput()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=VirtualOverlay())

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == DONE
    assert len(recording.clicks) == 1


def test_a_canvas_drag_over_a_passive_layer_still_hits_the_surface() -> None:
    surface_element = Element(id=1, role="AXImage", kind="canvas", label="",
                              frame=[0.0, 0.0, 800.0, 600.0], handle="surface")
    reader = FakeReader({
        "surface": {"AXRole": "AXImage", "AXFrame": [0.0, 0.0, 800.0, 600.0], "AXParent": "inner"},
        "inner": {"AXRole": "AXGroup", "AXParent": "group"},
        "group": {"AXRole": "AXGroup", "AXParent": "web"},
        "web": {"AXRole": "AXWebArea", "AXParent": "window"},
        "window": {"AXRole": "AXWindow"},
        "hint": {"AXRole": "AXGroup", "AXFrame": [0.0, 0.0, 800.0, 600.0], "AXParent": "group"},
    })
    reader.ax.hit = "hint"

    assert hitcheck.still_hits_point(reader, surface_element, 100.0, 100.0, snapshot(surface_element)) is True


def test_a_missing_hit_and_live_frame_do_not_verify_the_point() -> None:
    row = row_element()
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt"}})

    assert hitcheck.still_hits_point(reader, row, 250.0, 110.0, snapshot(row)) is False


def test_opening_a_row_without_live_geometry_or_hit_is_stale() -> None:
    row = row_element()
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt"}})
    recording = RecordingInput()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=VirtualOverlay())

    result = executor.run(parse_line("open #1"), snapshot(row), "en")

    assert result.status == STALE
    assert recording.clicks == []


def test_a_live_frame_verifies_the_point_when_the_hit_test_is_missing() -> None:
    row = row_element()
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt",
                                 "AXPosition": [100.0, 100.0], "AXSize": [300.0, 20.0]}})

    assert hitcheck.still_hits_point(reader, row, 250.0, 110.0, snapshot(row)) is True


def test_a_nested_button_cannot_stand_in_for_its_row() -> None:
    row = row_element()
    reader = FakeReader({
        "row": {"AXRole": "AXRow", "AXTitle": "file.txt", "AXFrame": row.frame},
        "delete": {"AXRole": "AXButton", "AXTitle": "Delete", "AXParent": "row"},
    })
    reader.ax.hit = "delete"

    assert not hitcheck.still_hits_point(reader, row, 250.0, 110.0, snapshot(row))
