from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import pytest

from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STALE, STOPPED
from runtime.result import Result
from runtime.snapshot import Element
from tests.actions.test_controlactions import FakeAX, FakeReader, RecordingExecutor, element, snapshot
from tests.support.moments import NativeDate

Takes = Callable[[object, object], object]


class ValueAX(FakeAX):
    """Controls that keep of a new value what the app they belong to makes of it."""

    def __init__(self, live: dict[str, dict[str, object]], takes: Takes) -> None:
        super().__init__(live)
        self.takes = takes

    def attr(self, handle: object, name: str) -> object:
        return self.live.get(handle, {}).get(name)

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        if name == "AXValue":
            self.live[handle][name] = self.takes(self.live[handle][name], value)
        return 0


class ValueReader(FakeReader):
    def __init__(self, live: dict[str, dict[str, object]], takes: Takes) -> None:
        self.ax = ValueAX(live, takes)

    def pump(self, seconds: float) -> None:
        """Let no real time pass while a value settles."""


def whole(held: object, asked: object) -> object:
    return asked


def nothing(held: object, asked: object) -> object:
    return held


def in_steps_of_ten(held: object, asked: object) -> object:
    return round(asked / 10) * 10


SLIDER = {"AXRole": "AXSlider", "AXTitle": "Volume", "AXValue": 5}
DATE = {"AXRole": "AXDateTimeArea", "AXTitle": "Due", "AXValue": NativeDate(datetime(2027, 3, 5, 12, 0))}


def setting(control: Element, live: dict[str, object], text: str,
            takes: Takes = whole) -> tuple[Result, RecordingExecutor]:
    executor = RecordingExecutor(ValueReader({"h1": dict(live)}, takes))

    return executor.run(parse_line(f'type #1 "{text}"'), snapshot(control), "en"), executor


def slider(**fields: object) -> Element:
    return element(1, "Volume", "AXSlider", "slider", value="5", value_range="0..100", **fields)


def due() -> Element:
    return element(1, "Due", "AXDateTimeArea", "datefield", value="2027-03-05 12:00")


@pytest.mark.parametrize("role, kind", [("AXSlider", "slider"), ("AXIncrementor", "stepper")])
def test_a_number_typed_into_a_slider_or_a_stepper_becomes_its_value(role: str, kind: str) -> None:
    control = element(1, "Volume", role, kind, value="5", value_range="0..100")

    result, executor = setting(control, {**SLIDER, "AXRole": role}, "30.5")

    assert result.status == DONE and "30.5" in result.detail
    assert executor.reader.ax.sets == [("h1", "AXValue", 30.5)]
    assert executor.typed == [] and executor.keys == [] and executor.clicks == []


def test_a_slider_that_stops_at_its_nearest_step_says_the_value_it_holds() -> None:
    result, _ = setting(slider(), SLIDER, "32", in_steps_of_ten)

    assert result.status == DONE and "30" in result.detail and "32" not in result.detail


def test_a_value_kept_in_single_precision_is_the_one_asked_for() -> None:
    control = element(1, "Volume", "AXSlider", "slider", value="0.3", value_range="0..1")

    result, _ = setting(control, {**SLIDER, "AXValue": 0.3}, "0.3", lambda held, asked: 0.30000001192092896)

    assert result.status == DONE


def test_a_slider_that_takes_no_value_is_a_failure_that_names_the_other_routes() -> None:
    result, executor = setting(slider(), SLIDER, "30", nothing)

    assert result.status == FAILED and "arrow keys" in result.detail and "5" in result.detail
    assert executor.typed == [] and executor.keys == []


@pytest.mark.parametrize("text", ["101", "-1"])
def test_a_number_outside_the_range_of_a_slider_is_never_set(text: str) -> None:
    result, executor = setting(slider(), SLIDER, text)

    assert result.status == FAILED and "0..100" in result.detail
    assert executor.reader.ax.sets == []


def test_words_typed_into_a_slider_are_still_refused() -> None:
    result, executor = setting(slider(), SLIDER, "louder")

    assert result.status == FAILED and "arrow keys" in result.detail
    assert executor.reader.ax.sets == []


def test_a_disabled_slider_is_never_set() -> None:
    result, executor = setting(slider(), {**SLIDER, "AXEnabled": 0}, "30")

    assert result.status == FAILED and executor.reader.ax.sets == []


def test_a_slider_another_one_took_the_place_of_is_never_set() -> None:
    result, executor = setting(slider(), {**SLIDER, "AXTitle": "Balance"}, "30")

    assert result.status == STALE and executor.reader.ax.sets == []


def test_a_stop_while_the_cursor_moves_leaves_the_slider_alone() -> None:
    executor = RecordingExecutor(ValueReader({"h1": dict(SLIDER)}, whole))
    executor._point_at = lambda *_: executor.stop.set() is not None

    result = executor.run(parse_line('type #1 "30"'), snapshot(slider()), "en")

    assert result.status == STOPPED and executor.reader.ax.sets == []


@pytest.mark.parametrize("text, held", [
    ("2027-04-01 09:15", "2027-04-01 09:15"),
    ("2027-04-01", "2027-04-01 12:00"),
    ("09:15", "2027-03-05 09:15"),
])
def test_a_date_control_takes_a_day_an_hour_or_both(text: str, held: str) -> None:
    result, executor = setting(due(), DATE, text)

    assert result.status == DONE and held in result.detail
    assert executor.typed == [] and executor.keys == []


def test_a_date_control_that_takes_no_date_is_not_typed_a_date_it_reads_in_another_order() -> None:
    result, executor = setting(due(), DATE, "2027-04-01", nothing)

    assert result.status == FAILED and "2027-03-05 12:00" in result.detail
    assert executor.typed == []


@pytest.mark.parametrize("live, text", [(DATE, "4/1/2027"), (DATE, "09:15 PM"), ({**DATE, "AXValue": "3/5/2027"}, "2027-04-01")])
def test_a_date_control_is_typed_into_when_the_text_or_its_value_is_not_a_date(
        live: dict[str, object], text: str) -> None:
    result, executor = setting(due(), {**live, "AXFocused": True}, text)

    assert result.status == DONE and executor.typed == [text]
