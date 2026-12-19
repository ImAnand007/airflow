import math

import pytest

from runtime import vision

FRAME = [100.0, 200.0, 1000.0, 800.0]


def test_valid_boxes_are_placed_inside_the_window() -> None:
    elements = vision.elements_from_text([("Open", [0.1, 0.2, 0.3, 0.4])], FRAME, set(), 1, 10)

    assert [element.frame for element in elements] == [[200.0, 360.0, 300.0, 320.0]]
    assert elements[0].id == 1 and elements[0].label == "Open"


@pytest.mark.parametrize("box", [
    [math.nan, 0.0, 0.5, 0.5],
    [0.0, math.inf, 0.5, 0.5],
    [0.0, 0.0, math.inf, 0.5],
    [0.0, 0.0, 0.5, -math.inf],
])
def test_non_finite_boxes_are_rejected(box: list[float]) -> None:
    assert vision.elements_from_text([("Open", box)], FRAME, set(), 1, 10) == []


@pytest.mark.parametrize("box", [
    None,
    "box",
    [0.0, 0.0, 0.5],
    [0.0, 0.0, 0.5, 0.5, 0.0],
    [True, 0.0, 0.5, 0.5],
    ["0", "0", "0.5", "0.5"],
])
def test_invalid_boxes_are_rejected(box: object) -> None:
    assert vision.elements_from_text([("Open", box)], FRAME, set(), 1, 10) == []


@pytest.mark.parametrize("box", [
    [0.1, 0.1, 0.0, 0.5],
    [0.1, 0.1, 0.5, 0.0],
    [0.1, 0.1, -0.2, 0.5],
    [0.1, 0.1, 0.5, -0.2],
])
def test_empty_boxes_are_rejected(box: list[float]) -> None:
    assert vision.elements_from_text([("Open", box)], FRAME, set(), 1, 10) == []


@pytest.mark.parametrize("box", [
    [-0.01, 0.1, 0.2, 0.2],
    [0.1, -0.01, 0.2, 0.2],
    [0.9, 0.1, 0.2, 0.2],
    [0.1, 0.9, 0.2, 0.2],
])
def test_boxes_outside_the_normalized_window_are_rejected(box: list[float]) -> None:
    assert vision.elements_from_text([("Open", box)], FRAME, set(), 1, 10) == []


@pytest.mark.parametrize("frame", [
    [100.0, 200.0, 0.0, 800.0],
    [100.0, 200.0, -10.0, 800.0],
    [100.0, 200.0, 1000.0, 0.0],
    [100.0, 200.0, 1000.0, -800.0],
    [100.0, 200.0, math.inf, 800.0],
    [100.0, 200.0, 1000.0],
])
def test_invalid_frames_reject_every_box(frame: list[float]) -> None:
    assert vision.elements_from_text([("Open", [0.0, 0.0, 0.5, 0.5])], frame, set(), 1, 10) == []


def test_negative_display_origins_are_allowed() -> None:
    frame = [-200.0, -100.0, 1000.0, 800.0]

    elements = vision.elements_from_text([("Open", [0.1, 0.2, 0.3, 0.4])], frame, set(), 1, 10)

    assert elements[0].frame == [-100.0, 60.0, 300.0, 320.0]


def test_insignificant_rounding_at_the_window_edges_is_tolerated_and_clamped() -> None:
    box = [-1e-12, -1e-12, 1.0 + 2e-12, 1.0 + 2e-12]

    elements = vision.elements_from_text([("Open", box)], FRAME, set(), 1, 10)

    assert elements[0].frame == FRAME


def test_overshoot_beyond_rounding_tolerance_is_rejected() -> None:
    assert vision.elements_from_text([("Open", [0.95, 0.1, 0.050001, 0.2])], FRAME, set(), 1, 10) == []


def test_zero_limit_adds_nothing() -> None:
    assert vision.elements_from_text([("Open", [0.1, 0.2, 0.3, 0.4])], FRAME, set(), 1, 0) == []


def test_negative_limit_adds_nothing() -> None:
    assert vision.elements_from_text([("Open", [0.1, 0.2, 0.3, 0.4])], FRAME, set(), 1, -1) == []


def test_invalid_boxes_are_skipped_and_valid_boxes_are_preserved() -> None:
    found = [
        ("Non finite", [0.0, 0.0, math.nan, 0.1]),
        ("Good", [0.1, 0.2, 0.3, 0.4]),
        ("Far", [0.9, 0.1, 0.2, 0.2]),
        ("Also good", [0.5, 0.5, 0.2, 0.2]),
    ]

    elements = vision.elements_from_text(found, FRAME, set(), 7, 10)

    assert [element.label for element in elements] == ["Good", "Also good"]
    assert [element.id for element in elements] == [7, 8]
