from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.consent import deletion_state_matches, focus_matches, selection_matches
from runtime.revision import is_same_element
from runtime.snapshot import Element, Snapshot

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 7}
PAGE = Binding("window", (0,), "page", "https://prices.example.org/")
ROW = Element(2, "AXRow", "row", "NLVE | 28.86", handle="row", frame=[0.0, 0.0, 90.0, 20.0], selected=True, focused=True)
BUY = Element(3, "AXButton", "button", "Buy", handle="buy", frame=[0.0, 40.0, 40.0, 20.0])


def prices(row: Element, title: str = "28.86 NLVE", binding: Binding | None = PAGE) -> Snapshot:
    return Snapshot(APP, title, [row, BUY], binding=binding)


@pytest.mark.parametrize("is_strict", [False, True])
def test_a_selected_row_whose_price_moved_on_is_the_one_that_was_planned(
        is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    planned, now = prices(ROW), prices(replace(ROW, id=1, label="NLVE | 28.91"), "28.91 NLVE")

    matches = (selection_matches(planned, now), focus_matches(planned, now), deletion_state_matches(planned, now),
               is_same_element(planned, now, parse_line("press #3")))

    assert matches == (not is_strict,) * 4


@pytest.mark.parametrize("changes", [
    {"handle": "another"}, {"label": "ORBT | 28.86"}, {"frame": [0.0, 20.0, 90.0, 20.0]}, {"focused": False},
    {"enabled": False}, {"selected": False},
])
def test_another_selection_is_not_the_one_that_was_planned(changes: dict) -> None:
    assert not deletion_state_matches(prices(ROW), prices(replace(ROW, **changes)))


def test_a_row_of_a_list_drawn_again_with_another_number_is_another_row() -> None:
    planned = prices(replace(ROW, label="Order 1001 | new"))

    assert not deletion_state_matches(planned, prices(replace(ROW, label="Order 1002 | new")))
    assert not is_same_element(planned, prices(replace(ROW, label="Order 1002 | new")), parse_line("press #2"))


def test_another_page_or_window_is_not_the_one_whose_title_moved_on() -> None:
    elsewhere = Binding("window", (0,), "page", "https://other.example.org/")

    assert not deletion_state_matches(prices(ROW), prices(ROW, "28.91 NLVE", elsewhere))
    assert not deletion_state_matches(prices(ROW, binding=None), prices(ROW, "Other", None))
