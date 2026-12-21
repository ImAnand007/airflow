"""Going to an edge or a screenful of the page in front, and what the read-back says.

Every test uses fakes: the wheel is a fake screen and the keys a fake keyboard, so no scroll, key
or window of this Mac is ever touched. The page is shaped like the ones measured live, a window
whose page is far taller than the fixed jump the wheel makes, so one jump never reaches its end
and only the read-back can say where the page stopped.
"""
from collections.abc import Iterator

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.host import events
from runtime.pageedge import EDGE_STEPS, scroll_page

from .scroll_fakes import (END, HOME, TRAVEL, FakePage, Keyboard, executor_for,
                           executor_without_page, front_page, snapshot)

SESSION = "en"


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def keyboard(keyboard_guard) -> Iterator[Keyboard]:
    """Make the key path of the executor reach the fake page instead of a blocked post."""
    made = Keyboard()
    events.use_keyboard(made)
    try:
        yield made
    finally:
        events.use_keyboard(keyboard_guard)


def test_going_to_the_bottom_of_a_long_page_presses_end_and_reports_the_edge(keyboard) -> None:
    page = FakePage()

    result = executor_for(page, keyboard).run(parse_line("scroll bottom"), snapshot(), SESSION)

    assert result.status == DONE
    assert keyboard.codes == [END]
    assert page.is_at_end
    assert result.detail == "the page is at its bottom"


def test_going_to_the_top_of_a_page_uses_the_home_key(keyboard) -> None:
    page = FakePage()
    page.wheel(-TRAVEL / 2)

    result = executor_for(page, keyboard).run(parse_line("scroll top"), snapshot(), SESSION)

    assert result.status == DONE
    assert keyboard.codes == [HOME]
    assert page.place == 0.0
    assert result.detail == "the page is at its top"


def test_a_page_that_ignores_the_end_key_is_turned_until_it_stops(keyboard) -> None:
    page = FakePage(keys_move=False)
    executor = executor_for(page, keyboard)

    result = executor.run(parse_line("scroll bottom"), snapshot(), SESSION)

    assert result.status == DONE and result.detail == "the page is at its bottom"
    assert executor.scroller.edge_turns == 3         # to the end, then one turn that moved nothing
    assert page.is_at_end


def test_a_page_that_keeps_moving_reports_the_edge_was_not_confirmed(keyboard) -> None:
    page = FakePage(rows=True, bounded=False, keys_move=False)
    executor = executor_for(page, keyboard)

    result = executor.run(parse_line("scroll bottom"), snapshot(), SESSION)

    assert result.status == DONE
    assert result.detail == "the page moved, but its bottom was not confirmed"
    assert executor.scroller.edge_turns == EDGE_STEPS
    assert page.offset > TRAVEL                      # it never stopped moving


def test_a_page_read_through_the_tops_of_its_rows_reaches_the_bottom(keyboard) -> None:
    page = FakePage(rows=True)

    result = executor_for(page, keyboard).run(parse_line("scroll bottom"), snapshot(), SESSION)

    assert result.status == DONE and result.detail == "the page is at its bottom"
    assert keyboard.codes == [END] and page.is_at_end


def test_scrolling_down_reports_that_the_page_moved(keyboard) -> None:
    page = FakePage()
    executor = executor_for(page, keyboard)

    result = executor.run(parse_line("scroll down"), snapshot(), SESSION)

    assert result.status == DONE and result.detail == ""
    assert executor.scroller.page_turns == 1 and executor.scroller.edge_turns == 0
    assert keyboard.codes == []
    assert page.offset > 0.0


def test_scrolling_down_a_page_that_does_not_move_says_so(keyboard) -> None:
    page = FakePage(wheel_moves=False)
    executor = executor_for(page, keyboard)

    result = executor.run(parse_line("scroll down"), snapshot(), SESSION)

    assert result.status == FAILED and result.detail == "the page did not move"
    assert page.offset == 0.0


def test_a_page_that_cannot_be_read_still_gets_its_wheel_turn(keyboard) -> None:
    executor = executor_without_page()

    result = executor.run(parse_line("scroll bottom"), snapshot(), SESSION)

    assert result.status == DONE and result.detail == "the page could not be read"
    assert executor.scroller.edge_turns == 1 and keyboard.codes == []


def test_a_direction_no_scroll_knows_is_refused() -> None:
    with pytest.raises(ValueError):
        scroll_page(front_page(FakePage()), "sideways")
