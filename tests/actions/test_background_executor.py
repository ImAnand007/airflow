import pytest

from runtime.effects import Effect
from runtime import executor
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.background import Delivery, as_result
from runtime.background.press import ACCEPTED
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.safety import AllowAll, StopFlag

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41, "path": "/Applications/Notes.app"}
MUSIC = {"name": "Music", "bundle_id": "com.apple.Music", "pid": 51, "path": "/System/Applications/Music.app"}


class FakeAS:
    def __init__(self, nodes):
        self.nodes = nodes
        self.actions = {}
        self.performed = []
        self.problem = 0
        self.effect = None

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.actions.get(handle, []))

    def AXUIElementPerformAction(self, handle, action):
        self.performed.append((handle, action))
        if self.problem:
            return self.problem
        if self.effect is not None:
            self.effect(handle, action)
        return 0

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        return -25205, None


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.front_pid = 0
        self.AS = FakeAS(self.nodes)

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name == "AXFrontmost" and isinstance(handle, str) and handle.startswith("app"):
            self.front_pid = int(handle[3:])
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def app_element(self, pid):
        return f"app{int(pid)}"


class FakeReader:
    def __init__(self):
        self.ax = FakeAX()
        self.records = {record["pid"]: record for record in (NOTES, MUSIC)}
        self.ax.front_pid = NOTES["pid"]

    def actual_front(self):
        return self.records.get(self.ax.front_pid, MUSIC)

    def front(self):
        return command_target.pinned_front(self) or self.actual_front()

    def running_apps(self):
        return list(self.records.values())

    def pump(self, seconds):
        return None


class Hands:
    def __init__(self):
        self.clicks, self.glides = [], []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y))
        return True

    def glide_to(self, x, y, ms=180, should_stop=None):
        self.glides.append((x, y))
        return True

    def pointer_position(self):
        return 0.0, 0.0


class FakeEvents:
    def __init__(self):
        self.keys, self.typed, self.posted = [], [], []
        self.on_click = None

    def press(self, combo, pid):
        self.keys.append((combo, pid))
        return True

    def type_text(self, text, pid):
        self.typed.append((text, pid))
        self.posted.append(("type", pid))
        return True

    def click(self, x, y, pid, count=1, button="left"):
        self.on_click = (x, y, pid)
        return True

    def wheel(self, dy, pid):
        self.posted.append(("wheel", pid))
        return True

    def screen_height(self):
        return 1000.0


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
def behind():
    reader = FakeReader()
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77}
    assert command_target.pin(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    return reader


@pytest.fixture
def hands():
    return Hands()


@pytest.fixture
def events():
    return FakeEvents()


def snapshot(*elements):
    return Snapshot(app=dict(NOTES), elements=list(elements))


def button():
    return Element(id=1, role="AXButton", kind="button", label="Archivo",
                   frame=[100.0, 100.0, 40.0, 20.0], handle="b")


def session_executor(reader, hands, events):
    ex = Executor(reader, AllowAll(), input_device=hands)
    ex.pid_events = events
    return ex


def test_a_press_on_a_button_behind_goes_through_accessibility_and_keeps_the_front(behind, hands, events):
    behind.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    behind.ax.AS.actions["b"] = ["AXPress"]
    behind.ax.AS.effect = lambda handle, action: behind.ax.nodes["b"].update(AXTitle="Listo")

    result = session_executor(behind, hands, events).run(parse_line("press #1"), snapshot(button()), "en")

    assert result.status == DONE and "via ax-press" in result.detail
    assert hands.clicks == [] and hands.glides == []
    assert behind.ax.front_pid == MUSIC["pid"]
    assert ("app41", "AXFrontmost", True) not in behind.ax.sets
    assert events.posted == []


def test_a_background_press_with_overlay_shows_the_cursor_and_never_glides_the_pointer(behind, hands, events):
    from runtime import wire
    from runtime.overlaybridge import OverlayBridge

    behind.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    behind.ax.AS.actions["b"] = ["AXPress"]
    behind.ax.AS.effect = lambda handle, action: behind.ax.nodes["b"].update(AXTitle="Listo")
    sent = []
    executor_under_test = Executor(behind, AllowAll(), input_device=hands, overlay=OverlayBridge(sent.append))
    executor_under_test.pid_events = events
    result = executor_under_test.run(parse_line("press #1"), snapshot(button()), "en")

    assert result.status == DONE and "via ax-press" in result.detail
    assert sent == [wire.Overlay("ring", frame=(100.0, 100.0, 40.0, 20.0), label="Archivo", ms=1200.0)]
    assert hands.clicks == [] and hands.glides == []
    assert behind.ax.front_pid == MUSIC["pid"]


def test_a_press_the_bridge_refuses_is_clicked_for_the_process_and_never_moves_the_pointer(behind, hands, events):
    behind.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    behind.ax.AS.actions["b"] = ["AXPress"]
    behind.ax.AS.problem = -25206
    behind.ax.element_at = lambda pid, x, y: "b"
    delivered = []

    def click(x, y, pid, count=1, button="left"):
        delivered.append((x, y, pid))
        behind.ax.nodes["b"].update(AXTitle="Listo")
        return True

    events.click = click

    result = session_executor(behind, hands, events).run(parse_line("press #1"), snapshot(button()), "en")

    assert result.status == DONE and "via pid-events" in result.detail
    assert delivered == [(120.0, 110.0, 41)]
    assert hands.clicks == [] and behind.ax.front_pid == MUSIC["pid"]


def test_typing_with_no_field_behind_is_typed_for_the_process_only(behind, hands, events):
    result = session_executor(behind, hands, events).run(parse_line('type "hola"'), snapshot(), "en")

    assert result.status == DONE and "via pid-events" in result.detail
    assert events.typed == [("hola", 41)]
    assert hands.clicks == [] and behind.ax.front_pid == MUSIC["pid"]


def test_a_system_shortcut_is_refused_and_the_process_never_receives_it(behind, hands, events):
    result = session_executor(behind, hands, events).run(parse_line("key cmd+space"), snapshot(), "en")

    assert result.status == FAILED and "the system handles" in result.detail
    assert events.keys == []


def test_an_ordinary_shortcut_goes_to_the_process_and_not_the_session(behind, hands, events):
    result = session_executor(behind, hands, events).run(parse_line("key cmd+s"), snapshot(), "en")

    assert result.status == DONE and "via pid-events" in result.detail
    assert events.keys == [("cmd+s", 41)]


def test_with_no_bridge_wired_the_press_runs_exactly_as_before(behind, hands):
    behind.ax.nodes["b"] = {"AXRole": "AXButton", "AXTitle": "Archivo"}
    ex = Executor(behind, AllowAll(), input_device=hands)

    result = ex.run(parse_line("press #1"), snapshot(button()), "en")

    assert result.status == DONE and "via " not in result.detail
    assert behind.ax.AS.performed == [("b", "AXPress")]


def test_a_delivery_read_back_is_marked_so_the_settle_can_skip_it():
    read_back = as_result(Delivery("ax-press", True, effect=Effect.VERIFIED), "press #1")
    accepted = as_result(Delivery("ax-press", True, ACCEPTED), "press #1")

    assert read_back.status == DONE and read_back.verified
    assert accepted.status == DONE and not accepted.verified


class StoppingReader(FakeReader):
    def __init__(self, stop):
        super().__init__()
        self.stop = stop

    def pump(self, seconds):
        self.stop.set()


def test_a_stop_during_paging_readback_stops_without_turning_the_wheel(hands):
    stop = StopFlag()
    reader = StoppingReader(stop)
    reader.ax.nodes["win"] = {"AXRole": "AXWindow", "AXWindowNumber": 77, "AXChildren": ["area"]}
    reader.ax.nodes["area"] = {"AXRole": "AXScrollArea", "AXChildren": [],
                               "AXVerticalScrollBar": "bar"}
    reader.ax.nodes["bar"] = {"AXRole": "AXScrollBar", "AXValue": 0.5, "AXMinValue": 0.0,
                              "AXMaxValue": 1.0}
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    assert command_target.pin(reader) is not None
    reader.ax.front_pid = MUSIC["pid"]
    events = FakeEvents()
    ex = Executor(reader, AllowAll(), stop, input_device=hands)
    ex.pid_events = events

    result = ex.run(parse_line("scroll down"), snapshot(), "en")

    assert result.status == STOPPED
    assert events.keys == [("pagedown", NOTES["pid"])] and events.posted == []
    assert hands.clicks == [] and hands.glides == []
