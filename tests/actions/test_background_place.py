import pytest

from runtime import executor
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll

from .background_fakes import FakeEvents
from .test_background import MUSIC, NOTES, FakeAX, FakeReader, Hands, element, pin, snapshot

ACTION_UNSUPPORTED = -25206
PLACE = [100.0, 100.0, 40.0, 20.0]
BELOW_THE_FOLD = [100.0, 900.0, 40.0, 20.0]
WINDOW_HEIGHT = 600.0


class ShownAccessibility(FakeAX):
    """Answers a hit test from the live frames, the topmost control first, and only inside the window."""

    def __init__(self):
        super().__init__()
        self.actions = []
        self.AS.AXUIElementCopyActionNames = lambda handle, _: (0, self.actions)
        self.AS.AXUIElementPerformAction = self.perform

    def perform(self, handle, action):
        self.AS.performed.append((handle, action))
        return 0 if action in self.actions else ACTION_UNSUPPORTED

    def element_at(self, pid, x, y):
        placed = [handle for handle, node in self.nodes.items() if _holds(node.get("AXFrame"), x, y)]
        return placed[-1] if placed and y < WINDOW_HEIGHT else None


class RevealingScroller:
    def __init__(self, frame):
        self.frame = frame

    def reveal(self, accessibility, handle, should_stop=None):
        accessibility.nodes[handle]["AXFrame"] = self.frame
        return True


def _holds(frame, x, y):
    return bool(frame) and frame[0] <= x <= frame[0] + frame[2] and frame[1] <= y <= frame[1] + frame[3]


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(executor.time, "sleep", lambda seconds: None)
    command_target.clear()
    yield
    command_target.clear()


@pytest.fixture
def behind():
    reader = FakeReader(other=MUSIC)
    accessibility = ShownAccessibility()
    accessibility.front_pid = MUSIC["pid"]
    reader.ax = accessibility
    pin(reader)

    return reader


def press(reader, control, live_frame, scroller=None):
    reader.ax.nodes[control.handle] = {"AXRole": control.role, "AXTitle": control.label, "AXFrame": live_frame}
    hands, events = Hands(), FakeEvents()
    session = Executor(reader, AllowAll(), input_device=hands)
    session._background_pointer = hands
    session.pid_events = events
    session.scroller = scroller

    return session.run(parse_line("press #1"), snapshot(NOTES, control), "en"), hands, events


def points(clicks):
    return [click[:2] for click in clicks]


def test_a_control_behind_shown_at_its_place_is_clicked_for_its_process_only(behind):
    result, hands, events = press(behind, element(frame=PLACE), PLACE)

    assert result.status == DONE
    assert events.clicks == [(120.0, 110.0, NOTES["pid"])] and hands.clicks == []


def test_a_control_behind_that_moved_since_the_read_is_not_clicked_at_its_old_place(behind):
    result, hands, events = press(behind, element(frame=PLACE), [100.0, 300.0, 40.0, 20.0])

    assert result.status == FAILED and "not touched at a guess" in result.detail
    assert events.clicks == [] and hands.clicks == []


def test_a_control_behind_covered_by_another_is_not_clicked(behind):
    behind.ax.nodes["b"] = {}
    behind.ax.nodes["sheet"] = {"AXRole": "AXSheet", "AXFrame": [0.0, 0.0, 500.0, 500.0]}

    result, hands, events = press(behind, element(frame=PLACE), PLACE)

    assert result.status == FAILED and "not touched at a guess" in result.detail
    assert events.clicks == [] and hands.clicks == []


def test_a_control_behind_scrolled_out_of_view_is_revealed_and_clicked_where_it_is_now(behind):
    hidden = element(frame=BELOW_THE_FOLD, offscreen=True)

    result, hands, events = press(behind, hidden, BELOW_THE_FOLD, RevealingScroller(PLACE))

    assert result.status == DONE
    assert events.clicks == [] and points(hands.clicks) == [(120.0, 110.0)]
    assert behind.ax.front_pid == MUSIC["pid"]


@pytest.mark.parametrize("role", ["AXTextField", "AXStaticText", "AXButton", "AXGroup"])
def test_a_press_behind_never_opens_the_context_menu_of_a_control_out_of_view(behind, role):
    behind.ax.actions = ["AXShowMenu"]
    hidden = element(role=role, kind="group", frame=BELOW_THE_FOLD, offscreen=True)

    result, hands, events = press(behind, hidden, BELOW_THE_FOLD, RevealingScroller(PLACE))

    assert result.status == DONE
    assert ("b", "AXShowMenu") not in behind.ax.AS.performed
    assert events.clicks == [] and points(hands.clicks) == [(120.0, 110.0)]
