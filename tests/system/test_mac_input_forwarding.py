from __future__ import annotations

from collections.abc import Callable

from runtime.host.base import DEFAULT_CLICK_SETTLE_SECONDS
from runtime.host.mac import _MacInput


class FakeKeys:
    def __init__(self, drag_finished: bool = True, click_finished: bool = True) -> None:
        self.clicks: list[tuple[float, float, int, Callable[[], bool] | None, str, float]] = []
        self.drags: list[tuple[float, float, float, float, int, Callable[[], bool] | None]] = []
        self.presses: list[str] = []
        self.texts: list[tuple[str, Callable[[], bool] | None]] = []
        self.glides: list[tuple[float, float, int, Callable[[], bool] | None]] = []
        self.released_modifiers = 0
        self.position = (12.0, 34.0)
        self.drag_finished = drag_finished
        self.click_finished = click_finished

    def press(self, combo: str) -> bool:
        self.presses.append(combo)
        return True

    def type_text(self, text: str, should_stop: Callable[[], bool] | None = None) -> bool:
        self.texts.append((text, should_stop))
        return True

    def click(self, x: float, y: float, count: int = 1,
              should_stop: Callable[[], bool] | None = None,
              button: str = "left", settle_s: float = DEFAULT_CLICK_SETTLE_SECONDS) -> bool:
        self.clicks.append((x, y, count, should_stop, button, settle_s))
        return self.click_finished

    def glide_to(self, x: float, y: float, ms: int = 180,
                 should_stop: Callable[[], bool] | None = None) -> bool:
        self.glides.append((x, y, ms, should_stop))
        return True

    def drag(self, x1: float, y1: float, x2: float, y2: float, ms: int = 350,
             should_stop: Callable[[], bool] | None = None) -> bool:
        self.drags.append((x1, y1, x2, y2, ms, should_stop))
        return self.drag_finished

    def pointer_position(self) -> tuple[float, float]:
        return self.position

    def release_modifiers(self) -> None:
        self.released_modifiers += 1


def test_click_forwards_unchanged_defaults() -> None:
    keys = FakeKeys()
    input_adapter = _MacInput(keys)

    finished = input_adapter.click(10.5, 20.5)

    assert finished is True
    assert keys.clicks == [(10.5, 20.5, 1, None, "left", 0.04)]


def test_click_returns_false_when_backend_cancels_the_click() -> None:
    keys = FakeKeys(click_finished=False)
    input_adapter = _MacInput(keys)

    finished = input_adapter.click(10.5, 20.5)

    assert finished is False


def test_click_forwards_right_button_count_stop_and_settle() -> None:
    keys = FakeKeys()
    input_adapter = _MacInput(keys)

    def should_stop() -> bool:
        return True

    input_adapter.click(1.0, 2.0, count=2, should_stop=should_stop, button="right", settle_s=0.25)

    assert keys.clicks == [(1.0, 2.0, 2, should_stop, "right", 0.25)]


def test_drag_forwards_duration_and_stop_callback() -> None:
    keys = FakeKeys()
    input_adapter = _MacInput(keys)

    def should_stop() -> bool:
        return False

    input_adapter.drag(1.0, 2.0, 3.0, 4.0, ms=120, should_stop=should_stop)

    assert keys.drags == [(1.0, 2.0, 3.0, 4.0, 120, should_stop)]


def test_drag_preserves_default_duration_and_returns_backend_status() -> None:
    keys = FakeKeys(drag_finished=False)
    input_adapter = _MacInput(keys)

    finished = input_adapter.drag(1.0, 2.0, 3.0, 4.0)

    assert finished is False
    assert keys.drags == [(1.0, 2.0, 3.0, 4.0, 350, None)]


def test_keyboard_and_pointer_methods_use_the_injected_backend() -> None:
    keys = FakeKeys()
    input_adapter = _MacInput(keys)

    def should_stop() -> bool:
        return False

    input_adapter.press("cmd+l")
    type_finished = input_adapter.type_text("hola", should_stop=should_stop)
    glide_finished = input_adapter.glide_to(5.0, 6.0, ms=90, should_stop=should_stop)
    position = input_adapter.pointer_position()
    input_adapter.release_modifiers()

    assert keys.presses == ["cmd+l"]
    assert keys.texts == [("hola", should_stop)]
    assert keys.glides == [(5.0, 6.0, 90, should_stop)]
    assert type_finished is True and glide_finished is True
    assert position == (12.0, 34.0)
    assert keys.released_modifiers == 1
