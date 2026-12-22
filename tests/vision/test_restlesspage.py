from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.perception.meaning import MAX_READS
from runtime.snapshot import Element, Snapshot
from tests.vision.test_meaning import settled

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 7}
PAGE = Binding("window", (0,), "page", "https://prices.example.org/")
BUY = Element(1, "AXButton", "button", "Buy", handle="buy", frame=[0.0, 0.0, 40.0, 20.0], in_web=True)
AMOUNT = Element(2, "AXTextField", "textfield", "Amount", handle="amount", frame=[0.0, 30.0, 40.0, 20.0], in_web=True, value="12")
LEVEL = Element(3, "AXSlider", "slider", "Level", handle="level", frame=[0.0, 60.0, 90.0, 20.0], in_web=True, value="0.4")
CODE = replace(AMOUNT, id=4, label="Code", handle="code", secure=True, value="")
NOISE = ("content",) * MAX_READS


def prices(*elements: Element, tick: int = 0, **changes: object) -> Snapshot:
    """A page whose clock is another one on every read."""
    window = {"window": f"28.{tick} NLVE", "texts": [f"08:58:{tick}"], "binding": PAGE, **changes}

    return Snapshot(app=dict(APP), elements=[replace(element) for element in elements or (BUY, AMOUNT, LEVEL, CODE)], **window)


@pytest.mark.parametrize("line", [
    "scroll #1", "drag #1 #2", "drag #3 20 0", "type #2 \"9\"", "type #4 \"secret\"", "copy #2", "back", "forward",
    "tab next", "tab close", "window left", "copy_page", "scroll down",
])
def test_a_line_runs_on_a_page_that_never_rests_while_its_place_is_as_planned(
        line: str, monkeypatch: pytest.MonkeyPatch) -> None:
    now = prices(tick=9)

    assert settled(parse_line(line), [now], before=prices(), reasons=NOISE) is now

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    keeps_running = line in ("scroll down", "type #2 \"9\"")
    assert (settled(parse_line(line), [now], before=prices(), reasons=NOISE) is now) is keeps_running


@pytest.mark.parametrize("line", ["scroll #2", "drag #1 #2", "type #2 \"9\"", "copy #2"])
@pytest.mark.parametrize("changes", [{"handle": "another"}, {"label": "Price"}, {"enabled": False}, {"value": "taken"}])
def test_a_line_does_not_run_on_a_control_that_is_not_the_one_planned(line: str, changes: dict) -> None:
    now = prices(BUY, replace(AMOUNT, **changes), LEVEL, CODE)

    assert settled(parse_line(line), [now], before=prices(), reasons=NOISE) is None


@pytest.mark.parametrize("line", ["back", "scroll down", "tab close"])
@pytest.mark.parametrize("changes", [
    {"binding": Binding("window", (0,), "page", "https://other.example.org/")}, {"dialog": "sheet"}, {"context_menu": True}])
def test_a_line_on_the_window_does_not_run_in_another_page_or_dialog(line: str, changes: dict) -> None:
    assert settled(parse_line(line), [prices(**changes)], before=prices(), reasons=NOISE) is None


def test_the_number_of_a_slider_that_moves_by_itself_does_not_drop_a_line_on_it() -> None:
    now = prices(BUY, AMOUNT, replace(LEVEL, value="0.5"), CODE)

    assert settled(parse_line("drag #3 20 0"), [now], before=prices(), reasons=NOISE) is now


def test_a_text_goes_to_its_field_although_the_press_before_it_moved_the_keyboard_late() -> None:
    now = prices(BUY, replace(AMOUNT, focused=True), LEVEL, CODE)

    assert settled(parse_line("type #2 \"9\""), [now], before=prices(), reasons=NOISE, last_verb="press") is now
