import time
import types
from collections.abc import Iterator

import pytest

from runtime import keys
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import REFUSED, STOPPED, Executor
from runtime.host import events
from runtime.safety import AllowAll, DenyAll, StopFlag, classify
from runtime.stop import ESCAPE, EscapeWatcher, GuardStop


def snap(bundle: str = "com.apple.Notes", elements: tuple = ()) -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 1}, elements=list(elements))


def el(i: int, label: str, role: str = "AXButton", kind: str = "button", **kw) -> Element:
    return Element(id=i, role=role, kind=kind, label=label, **kw)


def risk(line: str, s: Snapshot | None) -> str | None:
    r = classify(parse_line(line), s)
    return r.kind if r else None


class FakeKeyEvent:
    def __init__(self, fields: dict) -> None:
        self.fields = fields


class TapQuartz(types.ModuleType):
    kCGSessionEventTap = 0
    kCGHeadInsertEventTap = 0
    kCGEventTapOptionListenOnly = 1
    kCGEventKeyDown = 10
    kCGEventSourceUserData = 45
    kCGKeyboardEventKeycode = 9
    kCGKeyboardEventAutorepeat = 8
    kCGEventTapDisabledByTimeout = -2
    kCGEventTapDisabledByUserInput = -1

    def __init__(self) -> None:
        super().__init__("Quartz")
        self.callback = None

    def CGEventMaskBit(self, kind: int) -> int:
        return 1 << kind

    def CGEventTapCreate(self, *arguments: object) -> object:
        self.callback = arguments[-2]
        return object()

    def CGEventGetIntegerValueField(self, event: FakeKeyEvent, field: int) -> int:
        return event.fields.get(field, 0)


@pytest.fixture
def taps(keyboard_guard) -> Iterator[TapQuartz]:
    fake = TapQuartz()
    events.use_keyboard(fake)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def escape_press(quartz: TapQuartz, keycode: int = ESCAPE, repeat: int = 0, ours: bool = False) -> None:
    fields = {quartz.kCGKeyboardEventKeycode: keycode, quartz.kCGKeyboardEventAutorepeat: repeat,
              quartz.kCGEventSourceUserData: keys.MAGIC if ours else 0}
    quartz.callback(None, quartz.kCGEventKeyDown, FakeKeyEvent(fields), None)


def escape_watcher(taps: TapQuartz, stop: StopFlag, releases: list[int], window_s: float = 10.0) -> EscapeWatcher:
    watcher = EscapeWatcher(stop, window_s=window_s)
    watcher._release = lambda: releases.append(1) or 0
    watcher._create_tap(taps)
    return watcher


def test_a_single_escape_does_not_stop(taps: TapQuartz) -> None:
    stop, releases = StopFlag(), []
    escape_watcher(taps, stop, releases)

    escape_press(taps)

    assert not stop.is_set() and releases == []


def test_two_escape_presses_within_the_window_stop_and_let_go(taps: TapQuartz) -> None:
    stop, releases = StopFlag(), []
    escape_watcher(taps, stop, releases)

    escape_press(taps)
    assert not stop.is_set() and releases == []

    escape_press(taps)

    assert stop.is_set() and releases == [1]


def test_double_escape_releases_held_input_even_when_already_stopped(taps: TapQuartz) -> None:
    stop = StopFlag()
    stop.set()
    held = ["key"]
    watcher = EscapeWatcher(stop, window_s=10.0)

    def release() -> int:
        count = len(held)
        held.clear()
        return count

    watcher._release = release
    watcher._create_tap(taps)

    escape_press(taps)
    escape_press(taps)

    assert stop.is_set() and held == []


def test_escape_presses_outside_the_window_do_not_stop(taps: TapQuartz) -> None:
    stop, releases = StopFlag(), []
    escape_watcher(taps, stop, releases, window_s=0.0)

    escape_press(taps)
    time.sleep(0.001)
    escape_press(taps)

    assert not stop.is_set() and releases == []


def test_our_own_escape_and_autorepeat_are_not_the_gesture(taps: TapQuartz) -> None:
    stop, releases = StopFlag(), []
    escape_watcher(taps, stop, releases)

    escape_press(taps, ours=True)
    escape_press(taps, ours=True)
    assert not stop.is_set() and releases == []

    escape_press(taps)
    escape_press(taps, repeat=1)

    assert not stop.is_set() and releases == []


class MachineAX:
    def __init__(self) -> None:
        self.pressed: list[tuple] = []

    def attrs(self, handle: str, names: tuple[str, ...]) -> dict[str, object]:
        return {"AXRole": "AXButton", "AXTitle": "Enviar", "AXEnabled": True} if handle == "h1" else {}


class MachineReader:
    def __init__(self, ax: MachineAX) -> None:
        self.ax = ax
        self._front = snap().app

    def front(self) -> dict:
        return self._front


def risky_executor(confirmer, stop: StopFlag, title: str = "Enviar"):
    ax = MachineAX()
    s = snap(elements=[el(1, title, handle="h1")])
    return Executor(MachineReader(ax), confirmer, stop), ax, s


def test_double_escape_stops_a_risky_action_through_the_shared_guard(taps: TapQuartz) -> None:
    stop, releases = GuardStop(), []
    escape_watcher(taps, stop, releases)

    escape_press(taps)
    escape_press(taps)
    assert stop.is_set()

    ex, ax, s = risky_executor(AllowAll(), stop)
    r = ex.run(parse_line("press #1"), s, "es")

    assert r.status == STOPPED and ax.pressed == []


def test_a_stop_during_the_question_stops_and_discards_the_yes() -> None:
    stop = StopFlag()

    class StopsWhileAsking:
        def __init__(self) -> None:
            self.questions: list[str] = []

        def ask(self, question: str, r, lang_code: str) -> bool:
            self.questions.append(r.kind)
            stop.set()
            return True

    confirmer = StopsWhileAsking()
    ex, ax, s = risky_executor(confirmer, stop)
    r = ex.run(parse_line("press #1"), s, "es")

    assert r.status == STOPPED and ax.pressed == [] and ex.consent.pending() is None

    stop.clear()
    ex.confirmer = DenyAll()
    again = ex.run(parse_line("press #1"), s, "es")

    assert (again.status, again.risk) == (REFUSED, "send")
    assert confirmer.questions == ["send"] and ax.pressed == []


def test_backspace_in_genuine_editable_text_is_not_a_risk() -> None:
    s = snap(elements=[el(1, "Nota", role="AXTextField", kind="textfield", focused=True, handle="h1")])

    assert risk("key backspace", s) is None
    assert risk("key delete", s) is None


def test_backspace_in_an_unknown_web_game_still_asks() -> None:
    game = snap(bundle="com.apple.Safari", elements=[el(1, "Tile", in_web=True)])

    assert risk("key backspace", game) == "delete"
    assert risk("key delete", None) == "delete"


def test_a_destructive_or_sending_combo_written_key_first_still_asks() -> None:
    s = snap()

    assert risk("key cmd+backspace", s) == "delete"
    assert risk("key cmd+delete", s) == "delete"
    assert risk("key delete+cmd", s) == "delete"
    assert risk("key delete+cmd+shift", s) == "delete"
    assert risk("key return+cmd", s) == "send"


def test_backspace_in_a_protected_field_asks_as_credentials() -> None:
    s = snap(elements=[el(1, "Contraseña", role="AXTextField", kind="securefield", secure=True, focused=True)])

    assert risk("key backspace", s) == "credentials"
