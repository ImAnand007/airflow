from __future__ import annotations

from collections.abc import Callable

from PIL import Image

from runtime import target as command_target
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import AX_ACTION_UNSUPPORTED, Executor
from runtime.focus import integration as focus_integration
from runtime.focus.schema import FocusDependencies
from runtime.picturescreen import Captured
from runtime.realtime.batches import BatchGuards, LineBatch
from runtime.result import Result
from tests.support.focus_borrow import FakeClock, ManualScheduler
from tests.support.focus_fakes import MUSIC, NOTES, FakeReader, Hands, Quiet


class LeasedQuiet(Quiet):
    def __init__(self, reader: FakeReader, hands: Hands) -> None:
        super().__init__(reader, hands)
        self.clock = FakeClock()
        self.scheduler = ManualScheduler(self.clock)

    def focus_dependencies(self) -> FocusDependencies:
        return FocusDependencies(
            reader=self.reader,
            pointer=self._background_pointer,
            clock=self.clock,
            scheduler=self.scheduler,
            should_stop=self.stop.is_set,
            is_input_uncertain=lambda: False,
        )


def make_reader(number: int | None = 77) -> FakeReader:
    reader = FakeReader(other=MUSIC)
    reader.by_pid[int(NOTES["pid"])] = NOTES
    reader.ax.nodes[f"app{NOTES['pid']}"] = {"AXFocusedWindow": "win", "AXMainWindow": "win"}
    node = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow"}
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


class LeasedHands(Hands):
    def __init__(self) -> None:
        super().__init__()
        self.after_first_click: Callable[[], None] | None = None

    def click(self, x: float, y: float, count: int = 1, should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = 0.04) -> bool:
        for index in range(count):
            if should_stop is not None and should_stop():
                return False

            self.clicks.append((x, y))
            self.position = (x, y)
            if index == 0 and self.after_first_click is not None:
                self.after_first_click()

        return True


def run_batch(executor: Executor, lines: list[str],
              after: Callable[[int, Result], None] | None = None,
              before: Callable[[int], None] | None = None,
              ensure_pin: bool = False) -> tuple[str, list[Result]]:
    results: list[Result] = []
    guards = BatchGuards(is_stopped=executor.stop.is_set, is_guided=lambda: False)

    def perform(raw: str, action: Action) -> Result:
        if before is not None:
            before(len(results) + 1)
        if ensure_pin:
            focus_integration.ensure_target(executor.reader)
        result = executor.run(action, snapshot(), "en")
        results.append(result)
        if after is not None:
            after(len(results), result)
        return result

    outcome = LineBatch(parse_line, perform, guards).run(lines)
    return outcome.result, results


class IdleTask:
    def is_running(self) -> bool:
        return False

    def consume_screen_change(self) -> bool:
        return False

    def start(self, text: str) -> str:
        return "done"

    def status(self) -> str:
        return "done"

    def stop(self) -> str:
        return "stopped"

    def cancel(self) -> None:
        return None

    def held_stop_revision(self) -> int | None:
        return None


class LeasedScreen:
    def __init__(self) -> None:
        self.image = Image.new("RGB", (60, 60), (255, 255, 255))
        self.captures = 0

    def is_enabled(self) -> bool:
        return True

    def capture(self, context: object) -> Captured:
        self.captures += 1
        return Captured(self.image.copy(), [0.0, 0.0, 60.0, 60.0], self, 7)


def production_snapshot(handle: str = "b", label: str = "Archivo") -> Snapshot:
    element = Element(id=1, role="AXButton", kind="button", label=label,
                      frame=[100.0, 100.0, 40.0, 20.0], handle=handle)
    return Snapshot(app=dict(NOTES), window="Notes", binding=Binding("win"),
                    stats={"window": {}}, elements=[element])
