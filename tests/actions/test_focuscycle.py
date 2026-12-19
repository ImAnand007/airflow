from collections.abc import Iterator
from contextlib import nullcontext

import pytest

from tests.support.focus_fakes import CHROME, FINDER, MUSIC, NAME, NOTES, TARGET, USER, Browser, FakeReader, Hands, Quiet, Refusing
from runtime import executor, handback, preferences
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED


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


@pytest.fixture
def hands() -> Hands:
    return Hands()


def pin(reader, record=NOTES, window="win", number=77) -> None:
    reader.by_pid[record["pid"]] = record
    reader.ax.front_pid = record["pid"]
    reader.ax.nodes[f"app{record['pid']}"] = {"AXFocusedWindow": window, "AXMainWindow": window}
    reader.ax.nodes[window] = {"AXRole": "AXWindow", "AXWindowNumber": number}
    assert command_target.pin_window(reader) is not None
    reader.ax.front_pid = reader.other["pid"] if reader.other else 0


def a_button() -> Element:
    return Element(id=1, role="AXButton", kind="button", label="Archivo",
                   frame=[100.0, 100.0, 40.0, 20.0], handle="b")


def a_live_button(reader) -> None:
    reader.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}


def a_finder_name_field(reader, handle="name", window="win", value="sin título") -> None:
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedUIElement"] = handle
    reader.ax.nodes[f"app{FINDER['pid']}"]["AXFocusedWindow"] = window
    reader.ax.nodes[handle] = {"AXRole": "AXTextField", "AXValue": value, "AXWindow": window, "AXParent": "cell"}
    reader.ax.nodes["cell"] = {"AXRole": "AXCell"}
    reader.ax.AS.actions[handle] = ["AXConfirm", "AXCancel"]


def snapshot(record=NOTES, *elements) -> Snapshot:
    return Snapshot(app=dict(record), elements=list(elements))


def front_requests(reader) -> list[tuple]:
    return [change for change in reader.ax.sets if change[1] == "AXFrontmost"]


def test_a_pointer_action_with_an_unknown_front_app_does_not_take_the_front(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, NOTES)
    a_live_button(reader)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.unknown_front = True

    result = Quiet(reader, hands).run(parse_line("press #1"), snapshot(NOTES, a_button()), "en")

    assert result.status == FAILED and result.detail == "the window could not be brought to the front"
    assert hands.clicks == [] and front_requests(reader) == []


def test_a_pointer_action_in_another_window_of_the_same_app_does_not_take_the_front(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, NOTES)
    a_live_button(reader)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.front_pid = NOTES["pid"]
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "other", "AXMainWindow": "other"}
    reader.ax.nodes["other"] = {"AXRole": "AXWindow", "AXWindowNumber": 78}

    result = Quiet(reader, hands).run(parse_line("press #1"), snapshot(NOTES, a_button()), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert hands.clicks == [] and front_requests(reader) == []


def test_a_pointer_action_with_the_browsers_focused_window_missing_does_not_take_the_front(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, CHROME)
    a_live_button(reader)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.front_pid = CHROME["pid"]
    reader.ax.nodes[f"app{CHROME['pid']}"] = {}

    result = Quiet(reader, hands).run(parse_line("press #1"), snapshot(CHROME, a_button()), "en")

    assert result.status == FAILED and result.detail == "this needs the window in front"
    assert hands.clicks == [] and front_requests(reader) == []


def test_the_users_app_gets_the_front_back_after_each_action_that_needs_it(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, NOTES)
    a_live_button(reader)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.hit = "b"
    ex = Quiet(reader, hands)

    for _ in range(2):
        result = ex.run(parse_line("press #1"), snapshot(NOTES, a_button()), "en")
        assert result.status == DONE and "brought to the front for this" in result.detail
        assert reader.ax.front_pid == MUSIC["pid"]

    assert [handle for handle, name, value in reader.ax.sets if name == "AXFrontmost"] == [
        f"app{NOTES['pid']}", f"app{MUSIC['pid']}", f"app{NOTES['pid']}", f"app{MUSIC['pid']}"]


def test_a_third_app_the_user_went_to_keeps_the_front(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, NOTES)
    a_live_button(reader)
    reader.ax.AS.press_error = executor.AX_ACTION_UNSUPPORTED
    reader.ax.hit = "b"
    ex = Quiet(reader, hands)
    reader.by_pid[FINDER["pid"]] = FINDER

    hands.after_click = lambda: setattr(reader.ax, "front_pid", FINDER["pid"])

    result = ex.run(parse_line("press #1"), snapshot(NOTES, a_button()), "en")

    assert result.status == DONE and reader.ax.front_pid == FINDER["pid"]
    assert hands.moves == []


def test_a_browser_that_comes_forward_with_another_window_gives_the_front_back(background, hands) -> None:
    reader = FakeReader(other=MUSIC)
    pin(reader, CHROME, number=77)
    ex = Browser(reader, hands)

    result = ex.run(parse_line('open_url "https://example.com"'), snapshot(CHROME), "en")

    assert result.status == DONE and reader.ax.front_pid == MUSIC["pid"]
    assert ex.navigations == 1


def test_a_name_for_a_stale_field_is_not_written_and_no_keys_are_sent(background, hands) -> None:
    reader = FakeReader(other=CHROME)
    pin(reader, FINDER)
    a_finder_name_field(reader, handle="name")
    stale = Element(id=1, role="AXTextField", kind="textfield", label="", handle="old", focused=True)
    reader.ax.nodes["old"] = {"AXRole": "AXTextField", "AXFocused": True, "AXWindow": "win"}
    ex = Quiet(reader, hands)

    result = ex.run(parse_line(f'type "{NAME}"'), snapshot(FINDER, stale), "en")

    assert result.status == FAILED and result.detail == "the field is not focused in its window"
    assert ex.sent == []
    assert not [change for change in reader.ax.sets if change[1] in ("AXValue", "AXSelectedText")]


def test_a_name_without_snapshot_focus_cannot_move_to_another_field(background, hands) -> None:
    reader = FakeReader(other=CHROME)
    pin(reader, FINDER)
    a_finder_name_field(reader, handle="first")

    class FocusChange:
        def acting(self) -> nullcontext:
            a_finder_name_field(reader, handle="second")
            return nullcontext()

    executor = Quiet(reader, hands)
    executor.takeover = FocusChange()
    result = executor.run(parse_line(f'type "{NAME}"'), snapshot(FINDER), "en")

    assert result.status == FAILED and result.detail == "the field is not focused in its window"
    assert executor.sent == []
    assert not reader.ax.sets


def test_a_user_app_that_cannot_be_asked_for_leaves_the_front_where_it_is() -> None:
    reader, pointer = Refusing(USER), Hands()
    taken = handback.remember(reader, TARGET, pointer)
    pointer.position = (1.0, 1.0)
    reader.pid = TARGET

    handback.give_back(reader, taken, pointer)

    assert pointer.moves == []
