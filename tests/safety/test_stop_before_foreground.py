from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from runtime import executor, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import STOPPED, Executor, Result
from runtime.handback import Pointer
from runtime.safety import AllowAll, StopFlag
from tests.support.focus_fakes import MUSIC, NOTES, FakeAX, FakeReader, Hands


class StopOnFocusAX(FakeAX):
    def __init__(self, stop: StopFlag) -> None:
        super().__init__()
        self.stop = stop

    def set_attr(self, handle: object, name: str, value: object) -> int:
        result = super().set_attr(handle, name, value)
        if name == "AXFocused" and value is True:
            self.stop.set()
        return result


class StopDuringValidationReader(FakeReader):
    def __init__(self, stop: StopFlag) -> None:
        super().__init__(other=MUSIC)
        self.stop = stop
        self.armed = False

    def actual_front(self) -> dict | None:
        front = super().actual_front()
        if self.armed:
            self.stop.set()
        return front


class StopDuringHandbackPointer:
    def __init__(self, stop: StopFlag) -> None:
        self.stop = stop
        self.position = (300.0, 200.0)

    def pointer_position(self) -> tuple[float, float]:
        self.stop.set()
        return self.position

    def pointer_idle_seconds(self) -> float:
        return 60.0

    def move_pointer(self, x: float, y: float) -> None:
        self.position = (x, y)


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    try:
        yield
    finally:
        command_target.clear()


@pytest.fixture
def background(tmp_path: Path) -> Iterator[None]:
    preferences.save(preferences.Preferences(background=True), path=tmp_path / "settings.json")
    try:
        yield
    finally:
        preferences.reset()


def pin_notes(reader: FakeReader) -> None:
    reader.by_pid[NOTES["pid"]] = NOTES
    reader.ax.front_pid = NOTES["pid"]
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]


def make_executor(reader: FakeReader, stop: StopFlag, pointer: Pointer | None = None) -> Executor:
    instance = Executor(reader, dry_run=True, stop=stop)
    instance._background_pointer = pointer if pointer is not None else Hands()
    return instance


def foreground_requests(reader: FakeReader) -> list[tuple[object, str, object]]:
    return [change for change in reader.ax.sets if change[1] == "AXFrontmost"]


def assert_stopped_before_foreground(reader: FakeReader, instance: Executor, result: Result | None) -> None:
    assert result is not None and result.status == STOPPED
    assert reader.ax.front_pid == MUSIC["pid"]
    assert foreground_requests(reader) == []
    assert reader.ax.AS.performed == []
    assert getattr(instance._ctx, "handback", None) is None


def test_stop_set_before_validation_does_not_bring_the_target_forward(background: None) -> None:
    stop = StopFlag()
    stop.set()
    reader = FakeReader(other=MUSIC)
    pin_notes(reader)
    instance = make_executor(reader, stop)

    result = instance._pointer_allowed("press #1")

    assert_stopped_before_foreground(reader, instance, result)


def test_stop_during_target_validation_does_not_bring_the_target_forward(background: None) -> None:
    stop = StopFlag()
    reader = StopDuringValidationReader(stop)
    pin_notes(reader)
    reader.armed = True
    instance = make_executor(reader, stop)

    result = instance._pointer_allowed("press #1")

    assert stop.is_set()
    assert_stopped_before_foreground(reader, instance, result)


def test_stop_while_handback_is_remembered_leaves_no_stale_handback(background: None) -> None:
    stop = StopFlag()
    reader = FakeReader(other=MUSIC)
    pin_notes(reader)
    pointer = StopDuringHandbackPointer(stop)
    instance = make_executor(reader, stop, pointer)

    result = instance._pointer_allowed("press #1")

    assert stop.is_set()
    assert_stopped_before_foreground(reader, instance, result)


def test_stop_after_the_target_is_focused_keeps_the_handback(background: None) -> None:
    stop = StopFlag()
    reader = FakeReader(other=MUSIC)
    reader.ax = StopOnFocusAX(stop)
    pin_notes(reader)
    instance = make_executor(reader, stop)

    result = instance._pointer_allowed("press #1")

    assert result is None and stop.is_set()
    assert reader.ax.front_pid == NOTES["pid"]
    assert foreground_requests(reader) == [(f"app{NOTES['pid']}", "AXFrontmost", True)]
    assert instance._ctx.handback is not None and instance._ctx.brought_forward is True


def test_stop_after_focusing_stops_the_action_without_clicking(background: None) -> None:
    stop = StopFlag()
    reader = FakeReader(other=MUSIC)
    reader.ax = StopOnFocusAX(stop)
    pin_notes(reader)
    reader.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo", "AXEnabled": True}
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.hit = "b"
    hands = Hands()
    instance = Executor(reader, AllowAll(), stop, dry_run=True, input_device=hands)
    instance.dry_run = False
    instance._background_pointer = hands
    button = Element(id=1, role="AXButton", kind="button", label="Archivo",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="b")

    result = instance.run(parse_line("press #1"), Snapshot(app=dict(NOTES), elements=[button]), "en")

    assert result.status == STOPPED and hands.clicks == []
    assert reader.ax.front_pid == NOTES["pid"]
    assert getattr(instance._ctx, "handback", None) is None
