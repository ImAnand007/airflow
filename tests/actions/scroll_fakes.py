import types
from collections.abc import Callable, Iterator

from runtime.axtree import Snapshot
from runtime.executor import Executor
from runtime.layout import KEYCODES
from runtime.pageedge import FrontPage
from runtime.safety import AllowAll
from runtime.scroll import PAGE_FRACTION, Scroller

APP = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 71, "path": "/Applications/Safari.app"}
SCREEN_HEIGHT = 1000.0
PAGE_SCREENS = 40
# How far down the page goes: its bottom is reached when the last screenful is showing.
TRAVEL = (PAGE_SCREENS - 1) * SCREEN_HEIGHT
HOME, END = KEYCODES["home"], KEYCODES["end"]
EDGE_CODES = {"home": HOME, "end": END}


class HostArray:
    """An array as a host hands it over: it can be walked, and it is not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self) -> Iterator:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through the decoded read."""


class FakeAS:
    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        return 0


class FakeAX:
    """The accessibility of one window, read the way a host answers it."""

    def __init__(self, nodes: dict) -> None:
        self.nodes = nodes
        self.AS = FakeAS()

    def attr(self, handle: object, name: str) -> object:
        return self.nodes.get(handle, {}).get(name)

    def attr_raw(self, handle: object, name: str) -> object:
        value = self.attr(handle, name)
        if name == "AXChildren" and value is not None:
            return HostArray(value)
        if name == "AXFrame" and value is not None:
            return HostValue()

        return value

    def attrs(self, handle: object, names: list[str]) -> dict:
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def app_element(self, pid: int) -> str:
        return f"app{int(pid)}"


class FakePage:
    """A page in a window whose place the keys and the wheel move.

    It answers through a scroll bar, or through the tops of its rows when it has none.
    """

    def __init__(self, rows: bool = False, bounded: bool = True, keys_move: bool = True,
                 wheel_moves: bool = True) -> None:
        self.rows = rows
        self.bounded = bounded
        self.keys_move = keys_move
        self.wheel_moves = wheel_moves
        self.offset = 0.0
        self.bar = {"AXRole": "AXScrollBar", "AXValue": 0.0, "AXMinValue": 0.0, "AXMaxValue": 1.0}
        self.frames = {f"row{index}": [0.0, 100.0 + index * 20.0, 200.0, 20.0] for index in range(4)}
        self.ax = FakeAX(self._nodes())

    @property
    def place(self) -> float:
        """How far down the page the view sits: 0.0 at its top, 1.0 at its bottom."""
        return self.bar["AXValue"]

    @property
    def is_at_end(self) -> bool:
        return self.offset >= TRAVEL - 1.0

    def key(self, combo: str) -> None:
        """The page's own answer to a key: the edge keys go to an end of the page."""
        if not self.keys_move:
            return
        if combo == "end":
            self._place(TRAVEL)
        if combo == "home":
            self._place(0.0)

    def wheel(self, dy: float) -> None:
        """Turn the page: a positive delta moves the view towards the top of the page."""
        if self.wheel_moves:
            self._place(self.offset - dy)

    def _place(self, offset: float) -> None:
        clamped = min(TRAVEL, max(0.0, offset)) if self.bounded else max(0.0, offset)
        self.offset = clamped
        self.bar["AXValue"] = min(1.0, clamped / TRAVEL)
        for handle, frame in self.frames.items():
            frame[1] = 100.0 + int(handle[3:]) * 20.0 - self.offset

    def _nodes(self) -> dict:
        area = {"AXRole": "AXScrollArea", "AXChildren": []}
        nodes = {f"app{APP['pid']}": {"AXFocusedWindow": "win", "AXMainWindow": "win"},
                 "win": {"AXRole": "AXWindow", "AXChildren": ["area"]},
                 "area": area}
        if not self.rows:
            area["AXVerticalScrollBar"] = "bar"
            nodes["bar"] = self.bar
            return nodes

        area["AXChildren"] = ["web"]
        nodes["web"] = {"AXRole": "AXWebArea", "AXChildren": list(self.frames)}
        for handle, frame in self.frames.items():
            nodes[handle] = {"AXRole": "AXRow", "AXFrame": frame}

        return nodes


class Wheel:
    """The screen's wheel, applied to the fake page."""

    def __init__(self, page: FakePage, height: float = SCREEN_HEIGHT) -> None:
        self.page = page
        self.height = height

    def wheel(self, dy: float) -> None:
        self.page.wheel(dy)

    def screen_height(self) -> float:
        return self.height


class CountingScroller(Scroller):
    """The real wheel in small steps, counting the turns the read-back asked for."""

    def __init__(self, events: object) -> None:
        super().__init__(events)
        self.edge_turns = 0
        self.page_turns = 0

    def edge(self, direction: str, should_stop: Callable[[], bool] | None = None) -> bool:
        self.edge_turns += 1
        return super().edge(direction, should_stop=should_stop)

    def page(self, direction: str, fraction: float = PAGE_FRACTION,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.page_turns += 1
        return super().page(direction, fraction, should_stop)


class Keyboard:
    """A keyboard bridge that hands every pressed key code to the page."""

    kCGEventSourceUserData = 45
    kCGKeyboardEventKeycode = 9
    kCGEventFlagMaskCommand = 1 << 20
    kCGEventFlagMaskShift = 1 << 17
    kCGEventFlagMaskAlternate = 1 << 19
    kCGEventFlagMaskControl = 1 << 18

    def __init__(self) -> None:
        self.codes: list[int] = []
        self.on_key: Callable[[int], None] | None = None

    def CGEventCreateKeyboardEvent(self, source: None, code: int, down: bool) -> object:
        event = types.SimpleNamespace(fields={})
        if down:
            self.codes.append(code)
            if self.on_key is not None:
                self.on_key(code)

        return event

    def CGEventKeyboardSetUnicodeString(self, event: object, length: int, text: str) -> None:
        return None

    def CGEventSetFlags(self, event: object, flags: int) -> None:
        return None

    def CGEventSetIntegerValueField(self, event: object, field: int, value: int) -> None:
        event.fields[field] = value

    def CGEventGetIntegerValueField(self, event: object, field: int) -> int:
        return event.fields.get(field, 0)

    def CGEventPost(self, tap: int, event: object) -> None:
        return None

    def CGEventPostToPid(self, pid: int, event: object) -> None:
        return None


class Reader:
    """The app in front with its page, and the pump a read-back waits on."""

    def __init__(self, page: FakePage | None = None) -> None:
        self.ax = page.ax if page is not None else FakeAX({})
        self.pumped = 0

    def actual_front(self) -> dict:
        return dict(APP)

    def front(self) -> dict:
        return dict(APP)

    def pump(self, seconds: float = 0.05) -> None:
        self.pumped += 1


class Hands:
    """A pointer already over the page, so aiming glides nowhere."""

    def pointer_position(self) -> tuple[float, float]:
        return (500.0, 400.0)

    def pointer_idle_seconds(self) -> float:
        return 60.0

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        return True


class FramedExecutor(Executor):
    """An executor whose window frame is known without asking the system."""

    def _window_frame(self, snap: object) -> list[float]:
        return [0.0, 0.0, SCREEN_HEIGHT, 800.0]


def executor_for(page: FakePage, keyboard: Keyboard) -> FramedExecutor:
    """An executor over the fake page, with the real scroller on the fake screen."""
    keyboard.on_key = lambda code: page.key(next(combo for combo, key in EDGE_CODES.items() if key == code))
    executor = FramedExecutor(Reader(page), AllowAll(), input_device=Hands())
    executor.scroller = CountingScroller(Wheel(page))

    return executor


def executor_without_page() -> FramedExecutor:
    """An executor over an app whose window cannot be read: the wheel is all that can be used."""
    executor = FramedExecutor(Reader(), AllowAll(), input_device=Hands())
    executor.scroller = CountingScroller(Wheel(FakePage()))

    return executor


def snapshot() -> Snapshot:
    return Snapshot(app=dict(APP), elements=[])


def front_page(page: FakePage) -> FrontPage:
    """The page in front of a fake reader, with the edge keys reaching the fake page."""
    return FrontPage(CountingScroller(Wheel(page)), Reader(page), lambda combo: page.key(combo) or True,
                     lambda: False)
