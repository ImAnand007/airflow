from __future__ import annotations

import pytest

from runtime.scroll import EDGE_SCREENS, direction_delta, page_distance, Scroller


class FakeEvents:
    def __init__(self, height: float) -> None:
        self.height = height
        self.wheels: list[float] = []

    def wheel(self, dy: float) -> None:
        self.wheels.append(dy)

    def screen_height(self) -> float:
        return self.height


@pytest.mark.parametrize(("height", "expected"), [(800.0, 360.0), (1000.0, 450.0), (1200.0, 480.0),
                                                  (2000.0, 480.0)])
def test_page_distance_uses_a_capped_default_stride(height: float, expected: float) -> None:
    assert page_distance(height) == expected


def test_ordinary_page_moves_less_than_half_a_standard_display_in_small_steps() -> None:
    events = FakeEvents(1000.0)

    assert Scroller(events).page("down") is True
    assert sum(events.wheels) == -450.0
    assert len(events.wheels) > 1
    assert all(abs(dy) <= 400.0 for dy in events.wheels)


def test_ordinary_page_keeps_up_and_down_symmetric() -> None:
    events = FakeEvents(1000.0)
    scroller = Scroller(events)

    scroller.page("down")
    down = sum(events.wheels)
    events.wheels.clear()
    scroller.page("up")

    assert sum(events.wheels) == -down == 450.0


def test_a_tall_display_caps_the_ordinary_page_stride() -> None:
    events = FakeEvents(2000.0)
    scroller = Scroller(events)

    scroller.page("down")
    down = sum(events.wheels)
    events.wheels.clear()
    scroller.page("up")

    assert down == -480.0 and sum(events.wheels) == 480.0


def test_an_explicit_fraction_override_is_not_capped_on_a_tall_display() -> None:
    events = FakeEvents(2000.0)
    scroller = Scroller(events)

    scroller.page("down", fraction=0.5)
    down = sum(events.wheels)
    events.wheels.clear()
    scroller.page("up", fraction=0.25)

    assert down == -1000.0 and sum(events.wheels) == 500.0


def test_direction_delta_shares_the_capped_stride_with_the_background_wheel_fallback() -> None:
    assert direction_delta("down", 2000.0) == -page_distance(2000.0) == -480.0
    assert direction_delta("up", 2000.0) == page_distance(2000.0) == 480.0
    assert direction_delta("bottom", 2000.0) == -EDGE_SCREENS * 2000.0
    assert direction_delta("top", 2000.0) == EDGE_SCREENS * 2000.0


def test_edges_keep_the_full_jump_to_the_top_or_bottom() -> None:
    events = FakeEvents(2000.0)
    scroller = Scroller(events)

    scroller.edge("bottom")
    bottom = sum(events.wheels)
    events.wheels.clear()
    scroller.edge("top")

    assert bottom == -EDGE_SCREENS * 2000.0
    assert sum(events.wheels) == EDGE_SCREENS * 2000.0


def test_a_stop_interrupts_a_capped_page_turn_part_way() -> None:
    events = FakeEvents(2000.0)
    asked = 0

    def should_stop() -> bool:
        nonlocal asked
        asked += 1
        return asked > 1

    assert Scroller(events).page("down", should_stop=should_stop) is False
    assert len(events.wheels) == 1
    assert sum(events.wheels) > -480.0
