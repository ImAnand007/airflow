"""A direction scroll delivered inside a window that is not in front, and what is read back.

Every test uses fakes: the accessibility layer is a dictionary and the wheel is recorded, so no
scroll and no window of this Mac is ever touched.
"""
import pytest

from runtime import executor
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.background import deliver
from runtime.background.press import ACCEPTED
from runtime.background.scroll import PAGE_DID_NOT_MOVE, WHEEL, WHEEL_NOT_SENT
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll
from runtime.scroll import EDGE_SCREENS, PAGE_FRACTION, Scroller, direction_delta

from .background_fakes import NOTES, FakeAX, FakeEvents, a_scroll_bar, ports, scroll_request

NOTES_APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC_APP = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}


class WheelEvents:
    """The screen-side events the pointer path uses: one wheel turn in pixels."""

    def __init__(self, height=1000.0):
        self.height = height
        self.wheels = []

    def wheel(self, dy: float) -> None:
        self.wheels.append(dy)

    def screen_height(self) -> float:
        return self.height


# ---- the delivery --------------------------------------------------------------------------

def test_a_direction_scroll_turns_the_wheel_in_the_process_with_the_page_distance():
    events, ax = FakeEvents(height=1000.0), FakeAX()
    a_scroll_bar(ax, value=0.0, maximum=1.0)
    events.on_wheel = lambda: ax.nodes["bar"].update(AXValue=0.5)

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok and outcome.via == WHEEL
    assert events.wheels == [(-PAGE_FRACTION * 1000.0, NOTES.pid)]


def test_the_distance_is_the_one_the_pointer_path_uses():
    assert direction_delta("down", 1000.0) == -PAGE_FRACTION * 1000.0
    assert direction_delta("up", 1000.0) == PAGE_FRACTION * 1000.0
    assert direction_delta("bottom", 1000.0) == -EDGE_SCREENS * 1000.0
    assert direction_delta("top", 1000.0) == EDGE_SCREENS * 1000.0

    events = WheelEvents()
    Scroller(events).page("down")
    assert sum(events.wheels) == direction_delta("down", 1000.0)
    events.wheels.clear()
    Scroller(events).edge("bottom")
    assert sum(events.wheels) == direction_delta("bottom", 1000.0)


def test_a_wheel_that_moved_the_page_is_believed():
    events, ax = FakeEvents(), FakeAX()
    a_scroll_bar(ax, value=0.2, maximum=1.0)
    events.on_wheel = lambda: ax.nodes["bar"].update(AXValue=0.4)

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok and outcome.detail == ""


def test_a_scroll_already_at_the_edge_is_done_and_says_so():
    events, ax = FakeEvents(), FakeAX()
    a_scroll_bar(ax, value=1.0, maximum=1.0)

    outcome = deliver(scroll_request("bottom"), ports(ax, events))

    assert outcome.ok and outcome.detail == "already at the bottom"


def test_a_scroll_with_nothing_to_read_back_is_accepted():
    events, ax = FakeEvents(), FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow"}

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok and outcome.detail == ACCEPTED


def test_a_wheel_that_moved_nothing_says_so():
    events, ax = FakeEvents(), FakeAX()
    a_scroll_bar(ax, value=0.5, maximum=1.0)

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == PAGE_DID_NOT_MOVE


def test_a_wheel_that_failed_is_tried_again_rather_than_remembered_as_unsupported():
    events, ax = FakeEvents(), FakeAX()
    a_scroll_bar(ax, value=0.5, maximum=1.0)

    first = deliver(scroll_request("down"), ports(ax, events))
    second = deliver(scroll_request("down"), ports(ax, events))

    assert not first.ok and not second.ok
    assert len(events.wheels) == 2


def test_a_wheel_that_could_not_be_sent_says_so():
    events, ax = FakeEvents(), FakeAX()
    events.sends = False
    a_scroll_bar(ax)

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == WHEEL_NOT_SENT


def test_a_window_with_no_scroll_bar_is_read_from_a_visible_element():
    events, ax = FakeEvents(), FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["row"]}
    ax.nodes["row"] = {"AXRole": "AXRow", "AXFrame": [0.0, 300.0, 200.0, 20.0]}
    events.on_wheel = lambda: ax.nodes["row"].update(AXFrame=[0.0, 260.0, 200.0, 20.0])

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok


# ---- the executor --------------------------------------------------------------------------

class Hands:
    def __init__(self):
        self.clicks, self.glides = [], []

    def pointer_position(self):
        return (0.0, 0.0)

    def pointer_idle_seconds(self):
        return 60.0

    def glide_to(self, x, y, ms=180, should_stop=None):
        self.glides.append((x, y))
        return True

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y))
        return True


class Reader:
    def __init__(self):
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (NOTES_APP, MUSIC_APP)}
        self.ax.front_pid = NOTES_APP["pid"]

    def actual_front(self):
        return self.records.get(self.ax.front_pid, MUSIC_APP)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self):
        return list(self.records.values())

    def pump(self, seconds):
        return None


@pytest.fixture(autouse=True)
def clean_target():
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(executor.time, "sleep", lambda seconds: None)


@pytest.fixture
def hands(monkeypatch):
    made = Hands()
    monkeypatch.setattr(Executor, "_background_pointer", made)
    return made


def behind() -> Reader:
    reader = Reader()
    reader.ax.nodes[f"app{NOTES_APP['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    a_scroll_bar(reader.ax)
    reader.ax.nodes["win"]["AXWindowNumber"] = 77
    assert command_target.pin(reader) is not None
    reader.ax.front_pid = MUSIC_APP["pid"]
    return reader


def screen():
    return Snapshot(app=dict(NOTES_APP), elements=[])


def test_a_direction_scroll_behind_turns_the_wheel_and_keeps_the_pointer(hands):
    reader = behind()
    events = FakeEvents(height=1000.0)
    events.on_wheel = lambda: reader.ax.nodes["bar"].update(AXValue=0.5)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.pid_events = events

    result = ex.run(parse_line("scroll down"), screen(), "en")

    assert result.status == DONE
    assert events.wheels == [(-PAGE_FRACTION * 1000.0, NOTES_APP["pid"])]
    assert hands.clicks == [] and hands.glides == []
    assert reader.ax.front_pid == MUSIC_APP["pid"]


def test_a_direction_scroll_that_moved_nothing_says_so_and_does_not_fall_back(hands):
    reader = behind()
    events = FakeEvents(height=1000.0)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.pid_events = events

    result = ex.run(parse_line("scroll down"), screen(), "en")

    assert result.status == FAILED and result.detail == PAGE_DID_NOT_MOVE
    assert hands.clicks == [] and hands.glides == []
    assert reader.ax.front_pid == MUSIC_APP["pid"]
