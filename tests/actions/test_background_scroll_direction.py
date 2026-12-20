"""A direction scroll delivered inside a window that is not in front, and what is read back.

Every test uses fakes: the accessibility layer is a dictionary and the keys and the wheel are
recorded, so no scroll and no window of this Mac is ever touched. The fake page is shaped like
what was measured on a real browser window behind another app: the page sits eight levels below
the window, the wheel changes nothing, the paging keys move it, and a page whose place cannot be
read is never believed.
"""
import pytest

from runtime import executor
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.background import deliver, verify
from runtime.background.scroll import (PAGE_DID_NOT_MOVE, PAGING, SCROLL_UNCONFIRMED, WHEEL,
                                       WHEEL_NOT_SENT)
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll
from runtime.scroll import EDGE_SCREENS, PAGE_FRACTION, Scroller, direction_delta

from .background_fakes import NOTES, FakeAX, FakeEvents, ports, scroll_request

NOTES_APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC_APP = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}
PAGE_DEPTH = 7
PAGE_STEP = 100.0
BAR_STEP = 0.25
SCREEN_HEIGHT = 1000.0
KEY_DIRECTIONS = {"pagedown": "down", "pageup": "up", "home": "top", "end": "bottom"}


class FakePage:
    """A page behind another app, as it was measured: the keys move it, the wheel does nothing."""

    def __init__(self, ax, rows=(0.0, 40.0, 80.0), bar=None, depth=PAGE_DEPTH):
        self.ax = ax
        self.rows = [f"row{index}" for index in range(len(rows))]
        self._build(rows, bar, depth)

    def _build(self, rows, bar, depth):
        self.ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["level1"]}
        for level in range(1, depth):
            self.ax.nodes[f"level{level}"] = {"AXRole": "AXGroup",
                                              "AXChildren": [f"level{level + 1}"]}
        area = {"AXRole": "AXScrollArea", "AXChildren": ["web"] if rows else []}
        self.ax.nodes[f"level{depth}"] = area
        if bar is not None:
            value, maximum = bar
            area["AXVerticalScrollBar"] = "bar"
            self.ax.nodes["bar"] = {"AXRole": "AXScrollBar", "AXValue": value,
                                    "AXMinValue": 0.0, "AXMaxValue": maximum}
        if not rows:
            return
        self.ax.nodes["web"] = {"AXRole": "AXWebArea", "AXChildren": list(self.rows)}
        for handle, top in zip(self.rows, rows):
            self.ax.nodes[handle] = {"AXRole": "AXRow", "AXFrame": [0.0, top, 200.0, 20.0]}

    def on_key(self, combo):
        """The page's own answer to a key: the paging keys move it one step, nothing else does."""
        direction = KEY_DIRECTIONS.get(combo)
        if direction is None:
            return
        self._shift(PAGE_STEP if direction in ("up", "top") else -PAGE_STEP)
        self._move_bar(direction)

    def _shift(self, by):
        for handle in self.rows:
            frame = self.ax.nodes[handle]["AXFrame"]
            self.ax.nodes[handle]["AXFrame"] = [frame[0], frame[1] + by, frame[2], frame[3]]

    def _move_bar(self, direction):
        if "bar" not in self.ax.nodes:
            return
        bar = self.ax.nodes["bar"]
        step = BAR_STEP if direction in ("down", "bottom") else -BAR_STEP
        bar["AXValue"] = min(bar["AXMaxValue"], max(bar["AXMinValue"], bar["AXValue"] + step))


def wired(page=None, height=SCREEN_HEIGHT):
    """The events of a target process whose app takes the paging keys and ignores the wheel."""
    events = FakeEvents(height=height)
    if page is not None:
        events.on_press = page.on_key

    return events


class WheelEvents:
    """The screen-side events the pointer path uses: one wheel turn in pixels."""

    def __init__(self, height=SCREEN_HEIGHT):
        self.height = height
        self.wheels = []

    def wheel(self, dy: float) -> None:
        self.wheels.append(dy)

    def screen_height(self) -> float:
        return self.height


# ---- the delivery --------------------------------------------------------------------------

def test_a_direction_scroll_moves_the_page_with_the_paging_keys_posted_to_the_process():
    ax = FakeAX()
    events = wired(FakePage(ax))

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok and outcome.via == PAGING
    assert events.keys == [("pagedown", NOTES.pid)] and events.wheels == []


def test_a_page_eight_levels_below_the_window_is_still_read():
    ax = FakeAX()
    FakePage(ax)

    page = verify.page_position(ax, "win")

    assert page is not None and page.tops == (0.0, 40.0, 80.0)


def test_a_page_already_at_the_top_is_done_and_says_so():
    ax = FakeAX()
    page = FakePage(ax, rows=(), bar=(0.0, 1.0))
    events = wired(page)

    outcome = deliver(scroll_request("up"), ports(ax, events))

    assert outcome.ok and outcome.detail == "already at the top"
    assert events.keys == [("pageup", NOTES.pid)]


def test_a_page_the_keys_did_not_move_is_failed():
    ax = FakeAX()
    FakePage(ax, rows=(), bar=(0.5, 1.0))
    events = wired()

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == PAGE_DID_NOT_MOVE
    assert outcome.via == WHEEL and events.keys == [("pagedown", NOTES.pid)]


def test_a_page_whose_place_cannot_be_read_is_never_accepted():
    ax = FakeAX()
    ax.nodes["win"] = {"AXRole": "AXWindow", "AXChildren": ["area"]}
    ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": []}
    events = wired()

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == SCROLL_UNCONFIRMED


def test_the_wheel_is_tried_when_the_paging_keys_change_nothing():
    ax = FakeAX()
    page = FakePage(ax)
    events = wired()
    events.on_wheel = lambda: page.on_key("pagedown")

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert outcome.ok and outcome.via == WHEEL
    assert events.keys == [("pagedown", NOTES.pid)] and len(events.wheels) == 1


def test_a_wheel_that_could_not_be_sent_says_so():
    ax = FakeAX()
    FakePage(ax, rows=(), bar=(0.5, 1.0))
    events = wired()
    events.sends = False

    outcome = deliver(scroll_request("down"), ports(ax, events))

    assert not outcome.ok and outcome.is_final and outcome.detail == WHEEL_NOT_SENT


def test_the_wheel_distance_is_the_one_the_pointer_path_uses():
    assert direction_delta("down", SCREEN_HEIGHT) == -PAGE_FRACTION * SCREEN_HEIGHT
    assert direction_delta("up", SCREEN_HEIGHT) == PAGE_FRACTION * SCREEN_HEIGHT
    assert direction_delta("bottom", SCREEN_HEIGHT) == -EDGE_SCREENS * SCREEN_HEIGHT
    assert direction_delta("top", SCREEN_HEIGHT) == EDGE_SCREENS * SCREEN_HEIGHT

    events = WheelEvents()
    Scroller(events).page("down")
    assert sum(events.wheels) == direction_delta("down", SCREEN_HEIGHT)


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


def behind(reader) -> Reader:
    reader.ax.nodes[f"app{NOTES_APP['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"]["AXWindowNumber"] = 77
    assert command_target.pin(reader) is not None
    reader.ax.front_pid = MUSIC_APP["pid"]

    return reader


def screen():
    return Snapshot(app=dict(NOTES_APP), elements=[])


def test_a_direction_scroll_behind_uses_the_paging_keys_and_keeps_the_pointer(hands):
    reader = Reader()
    page = FakePage(reader.ax)
    events = wired(page)
    behind(reader)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.pid_events = events

    result = ex.run(parse_line("scroll down"), screen(), "en")

    assert result.status == DONE
    assert events.keys == [("pagedown", NOTES_APP["pid"])] and events.wheels == []
    assert hands.clicks == [] and hands.glides == []
    assert reader.ax.front_pid == MUSIC_APP["pid"]


def test_a_direction_scroll_that_moved_nothing_says_so_and_does_not_fall_back(hands):
    reader = Reader()
    FakePage(reader.ax, rows=(), bar=(0.5, 1.0))
    events = wired()
    behind(reader)
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.pid_events = events

    result = ex.run(parse_line("scroll down"), screen(), "en")

    assert result.status == FAILED and result.detail == PAGE_DID_NOT_MOVE
    assert hands.clicks == [] and hands.glides == []
    assert reader.ax.front_pid == MUSIC_APP["pid"]
