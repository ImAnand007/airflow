from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import preferences
from runtime import target as command_target
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import AX_ACTION_UNSUPPORTED, DONE, FAILED, STALE, STOPPED, Executor
from runtime.focus.schema import FocusDependencies
from runtime.realtime.batches import BatchGuards, LineBatch
from runtime.result import Result
from tests.actions.background_fakes import FakeEvents
from tests.support.focus_borrow import FakeClock, ManualScheduler
from tests.support.focus_fakes import FINDER, MUSIC, NOTES, Hands, Quiet, FakeReader


class LeasedQuiet(Quiet):
    def __init__(self, reader: FakeReader, hands: Hands) -> None:
        super().__init__(reader, hands)
        self.clock = FakeClock()
        self.scheduler = ManualScheduler(self.clock)

    def _focus_dependencies(self) -> FocusDependencies:
        return FocusDependencies(
            reader=self.reader,
            pointer=self._background_pointer,
            clock=self.clock,
            scheduler=self.scheduler,
            should_stop=self.stop.is_set,
            is_input_uncertain=lambda: False,
        )


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def background(tmp_path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), str(tmp_path / "settings.json"))
    try:
        yield
    finally:
        preferences.reset()


def make_reader(number: int | None = 77) -> FakeReader:
    reader = FakeReader(other=MUSIC)
    reader.by_pid[int(NOTES["pid"])] = NOTES
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    node = {"AXRole": "AXWindow"}
    if number is not None:
        node["AXWindowNumber"] = number
    reader.ax.nodes["win"] = node
    return reader


def pin_notes(reader: FakeReader) -> None:
    reader.ax.front_pid = int(NOTES["pid"])
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = int(MUSIC["pid"])


def a_button() -> Element:
    return Element(id=1, role="AXButton", kind="button", label="Archivo",
                   frame=[100.0, 100.0, 40.0, 20.0], handle="b")


def foreground_setup(number: int | None = 77) -> FakeReader:
    reader = make_reader(number)
    pin_notes(reader)
    reader.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    reader.ax.AS.actions["b"] = ["AXPress"]
    reader.ax.AS.press_error = AX_ACTION_UNSUPPORTED
    reader.ax.hit = "b"
    return reader


def snapshot() -> Snapshot:
    return Snapshot(app=dict(NOTES), elements=[a_button()])


def front_requests(reader: FakeReader) -> list[tuple[object, str, object]]:
    return [change for change in reader.ax.sets if change[1] == "AXFrontmost"]


def run_batch(executor: Executor, lines: list[str],
              after: Callable[[int, Result], None] | None = None,
              before: Callable[[int], None] | None = None) -> tuple[str, list[Result]]:
    results: list[Result] = []
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    def perform(raw: str, action: Action) -> Result:
        if before is not None:
            before(len(results) + 1)
        result = executor.run(action, snapshot(), "en")
        results.append(result)
        if after is not None:
            after(len(results), result)
        return result

    outcome = LineBatch(parse_line, perform, guards).run(lines)
    return outcome.result, results


def test_four_foreground_actions_in_a_batch_share_one_activation_and_handback(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1"] * 4)

    assert outcome == "done" and [result.status for result in results] == [DONE] * 4
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]


def test_stop_mid_batch_stops_without_refocusing_or_giving_the_pointer_back(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def stop_before_second(index: int) -> None:
        if index == 2:
            instance.stop.set()

    outcome, results = run_batch(instance, ["press #1"] * 4, before=stop_before_second)

    assert outcome == "interrupted" and [result.status for result in results] == [DONE, STOPPED]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_pointer_movement_mid_batch_stops_without_refocusing_or_giving_the_pointer_back(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def move_after_first(index: int, _result: Result) -> None:
        if index == 1:
            hands.idle_in_seconds = 0.0
            hands.position = (10.0, 10.0)
            instance.clock.advance(0.05)

    outcome, results = run_batch(instance, ["press #1"] * 4, move_after_first)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, STOPPED]
    assert reader.ax.front_pid == NOTES["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_a_changed_window_mid_batch_is_stale_and_hands_the_front_back_once(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def open_a_sheet_after_first(index: int, _result: Result) -> None:
        if index == 1:
            reader.ax.nodes[f"app{NOTES['pid']}"]["AXFocusedWindow"] = "sheet"
            reader.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXParent": "win"}

    outcome, results = run_batch(instance, ["press #1"] * 4, open_a_sheet_after_first)

    assert outcome.startswith("failed") and [result.status for result in results] == [DONE, STALE]
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_third_app_mid_batch_is_refused_without_refocusing_or_touching_it(background) -> None:
    reader = foreground_setup()
    reader.by_pid[int(FINDER["pid"])] = FINDER
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def switch_to_finder(index: int, _result: Result) -> None:
        if index == 1:
            reader.ax.front_pid = int(FINDER["pid"])

    outcome, results = run_batch(instance, ["press #1"] * 4, switch_to_finder)

    assert outcome.startswith("failed") and results[1].status == FAILED
    assert reader.ax.front_pid == FINDER["pid"] and hands.moves == []
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]


def test_the_two_second_limit_releases_the_lease_without_refocusing(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def expire_after_first(index: int, _result: Result) -> None:
        if index == 1:
            instance.clock.advance(2.0)
            instance.scheduler.fire_due()

    outcome, results = run_batch(instance, ["press #1"] * 4, expire_after_first)

    assert outcome.startswith("failed") and results[1].status == FAILED
    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_background_process_delivery_runs_first_without_activating_the_window(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)
    events = FakeEvents()
    events.on_click = lambda: reader.ax.nodes["b"].update(AXTitle="Listo")
    instance.pid_events = events

    outcome, results = run_batch(instance, ["press #1", "key cmd+s"])

    assert outcome == "done" and [result.status for result in results] == [DONE, DONE]
    assert front_requests(reader) == [] and reader.ax.front_pid == MUSIC["pid"]
    assert hands.clicks == [] and hands.moves == [] and events.keys == [("cmd+s", NOTES["pid"])]


def test_an_exception_mid_batch_still_hands_the_front_back_once(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    def raise_after_first(index: int, _result: Result) -> None:
        if index == 1:
            raise RuntimeError("action failed")

    with pytest.raises(RuntimeError):
        run_batch(instance, ["press #1"] * 4, raise_after_first)

    assert reader.ax.front_pid == MUSIC["pid"] and hands.moves == [(300.0, 200.0)]
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_single_action_batch_keeps_per_action_activation_and_handback(background) -> None:
    reader = foreground_setup()
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1"])

    assert outcome == "done" and results[0].status == DONE
    assert "brought to the front for this" in results[0].detail
    assert front_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True),
                                      (f"app{MUSIC['pid']}", "AXFrontmost", True)]


def test_a_batch_without_window_proof_keeps_per_action_activation_and_handback(background) -> None:
    reader = foreground_setup(number=None)
    hands = Hands()
    instance = LeasedQuiet(reader, hands)

    outcome, results = run_batch(instance, ["press #1", "press #1"])

    assert outcome == "done" and [result.status for result in results] == [DONE, DONE]
    assert len(front_requests(reader)) == 4 and reader.ax.front_pid == MUSIC["pid"]
