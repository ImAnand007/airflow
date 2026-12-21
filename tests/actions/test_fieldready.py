from __future__ import annotations

from collections.abc import Callable

from runtime import settling
from runtime.actions import parse_line
from runtime.executor import FAILED
from runtime.snapshot import Element, Snapshot
from tests.support.keyfakes import Keyboard, LiveReader, clipboard, field, snapshot

WAITS = settling.Waits(poll_s=0.01, quiet_s=0.02, watch_quiet_s=0.08, first_s=0.3, maximum_s=0.2)


class Clock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def now(self) -> float:
        return self.seconds

    def pump(self, seconds: float) -> None:
        self.seconds += max(0.0, seconds)


class ScreenWatch:
    alive = True

    def __init__(self, said: str, sleeps: tuple[float, ...] = ()) -> None:
        self.said = said
        self.sleeps = sleeps
        self.asked: list[tuple[float, float, float]] = []

    def settle(self, mark: int, *, first_s: float, quiet_s: float, timeout_s: float,
               sleep: Callable[[float], None]) -> str:
        self.asked.append((first_s, quiet_s, timeout_s))
        for seconds in self.sleeps:
            sleep(seconds)

        return self.said


def element_screen(label: str) -> Snapshot:
    element = Element(1, "AXButton", "button", label, handle="button")

    return Snapshot(app={"pid": 1, "bundle_id": "test"}, window="Window", elements=[element])


def settle_helper(clock: Clock, read: Callable[[], Snapshot]) -> settling.Settle:
    return settling.Settle(WAITS, read, clock.pump, lambda: False, clock.now, 0.08, 0.15, 0.08)


def test_a_watch_is_given_the_documented_waits_inside_a_short_settle_maximum() -> None:
    clock = Clock()
    watch = ScreenWatch("quiet")
    reads: list[Snapshot] = []

    def read() -> Snapshot:
        screen = element_screen("changed")
        reads.append(screen)
        return screen

    fresh, spent = settle_helper(clock, read).before_next(
        element_screen("original"), (watch, 7), read_back=False)

    assert watch.asked == [(WAITS.first_s, WAITS.watch_quiet_s, settling.WATCH_TIMEOUT_IN_SECONDS)]
    assert fresh is reads[0] and spent == 0.0 and clock.seconds == 0.0


def test_a_changed_screen_is_confirmed_by_a_second_read_when_the_chain_budget_is_spent() -> None:
    clock = Clock()
    watch = ScreenWatch("deaf")
    screens = [element_screen("original"), element_screen("changed"), element_screen("changed")]
    reads: list[Snapshot] = []

    def read() -> Snapshot:
        screen = screens.pop(0) if len(screens) > 1 else screens[0]
        reads.append(screen)
        return screen

    fresh, _ = settle_helper(clock, read).before_next(
        element_screen("original"), (watch, 7), read_back=False)

    assert fresh is reads[-1]
    assert len(reads) == 3


def test_a_rapid_paste_after_a_read_back_line_still_refuses_lost_live_focus() -> None:
    reader = LiveReader()
    reader.ax.focus = "other"
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXEnabled=True)
    reader.ax.says("other", AXRole="AXButton", AXTitle="Send", AXEnabled=True)
    keys = Keyboard(reader)

    with clipboard("hola"):
        result = keys.run(parse_line("paste"), snapshot(field(handle="field", focused=True)), "en")

    assert result.status == FAILED
    assert "not an editable text field" in result.detail
    assert keys.pressed == []
