from __future__ import annotations

import pytest

from runtime.snapshot import Element, Snapshot
from tests.support.settling import BROWSER_APP, Brain, Hands, Reader, ReplanSession

WHOLE_WAIT = 3.0
POLL = 0.25
KEY, WIDE_BUTTON = [0.0, 0.0, 30.0, 30.0], [0.0, 90.0, 200.0, 44.0]
CONTROLS = {"A": ("button", KEY), "B": ("button", KEY), "Send": ("button", WIDE_BUTTON), "Terms": ("checkbox", KEY)}
LETTERS = CONTROLS | {"C": ("button", KEY), "D": ("button", KEY)}


class Keypad(ReplanSession):
    """A page where a pressed control is shown disabled until `returns_at`, when it has one.

    A control is named by the first word of its key, so that several can have one name.
    """

    def __init__(self, controls: dict[str, tuple[str, list[float]]] = CONTROLS) -> None:
        reader = Reader()
        self.controls = controls
        super().__init__(Brain([]), Hands(), reader, app=BROWSER_APP)
        self.disabled: set[str] = set()
        self.returns_at: dict[str, float] = {}
        self.says_until = 0.0

    def _read_front(self, heard: object) -> Snapshot:
        now = self.reader.seconds
        texts = [f"working {now}"] if now < self.says_until else []
        elements = [Element(index + 1, "AXButton", kind, label.split()[0], handle=label, frame=frame,
                            enabled=label not in self.disabled or now >= self.returns_at.get(label, float("inf")))
                    for index, (label, (kind, frame)) in enumerate(self.controls.items())]

        return Snapshot(app=self.app, window="Game", elements=elements, texts=texts)

    def press(self, label: str, then: str | None = None) -> tuple[float, Snapshot]:
        """Press a control and return how long the next turn waited for it, and what it then sees."""
        self.disabled.add(label)
        started = self.reader.seconds
        seen = self._once_it_answers(self._read_front(None), label, then)

        return self.reader.seconds - started, seen


def test_the_first_control_that_never_comes_back_is_given_the_whole_wait() -> None:
    assert Keypad().press("A")[0] == WHOLE_WAIT


def test_one_more_control_like_one_that_stayed_disabled_is_looked_at_once() -> None:
    page = Keypad()
    page.press("A")

    assert page.press("B")[0] == POLL


def test_a_used_key_does_not_hold_the_next_key_of_its_keypad() -> None:
    page = Keypad(LETTERS)

    assert page.press("A", then="B")[0] == 0.0
    assert page.press("B")[0] == POLL


@pytest.mark.parametrize("names", [("7", "8", "9", "0"), ("12A", "12B", "13A", "13B"), ("ñ", "ß", "я", "あ")])
def test_digits_seats_and_letters_of_any_alphabet_are_keys(names: tuple[str, ...]) -> None:
    page = Keypad({name: ("button", KEY) for name in names})

    assert page.press(names[0], then=names[1])[0] == 0.0


@pytest.mark.parametrize("names", [
    ("Save", "Close", "Share", "Print", "Undo"), ("Apply", "Next", "Back", "Cancel"), ("OK", "No", "Yes", "Add"),
    ("保存", "关闭", "分享", "打印"), ("Add 1", "Add 2", "Add 3", "Add 4"), ("+ 1", "+ 2", "+ 3", "+ 4"),
    ("x 1", "x 2", "x 3", "x 4")])
def test_buttons_of_one_size_that_work_for_a_moment_are_waited_for(names: tuple[str, ...]) -> None:
    page = Keypad({name: ("button", WIDE_BUTTON) for name in names})
    page.returns_at[names[0]] = 1.0

    waited, seen = page.press(names[0], then=names[1])

    assert waited == pytest.approx(1.0) and seen.elements[0].enabled


@pytest.mark.parametrize(("controls", "then"), [(CONTROLS, "B"), (LETTERS, "Send"), (LETTERS, "Terms"), (LETTERS, None)])
def test_a_button_that_answers_a_form_keeps_its_wait_before_another_one(controls: dict, then: str | None) -> None:
    assert Keypad(controls).press("A", then=then)[0] == WHOLE_WAIT


def test_the_next_key_of_a_keypad_that_is_used_too_does_not_end_the_wait() -> None:
    page = Keypad(LETTERS)
    page.disabled.add("B")

    assert page.press("A", then="B")[0] == WHOLE_WAIT


def test_a_control_of_another_shape_is_still_given_the_whole_wait() -> None:
    page = Keypad()
    page.press("A")

    assert page.press("Send")[0] == WHOLE_WAIT


def test_a_control_whose_screen_is_still_moving_is_waited_for() -> None:
    page = Keypad()
    page.press("A")
    page.returns_at["B"] = page.says_until = page.reader.seconds + 1.0

    waited, seen = page.press("B")

    assert waited == pytest.approx(1.0)
    assert seen.elements[1].enabled


def test_a_control_that_came_back_is_no_sign_that_others_stay_disabled() -> None:
    page = Keypad()
    page.returns_at["A"] = 1.0
    page.press("A")

    assert page.press("B")[0] == WHOLE_WAIT


def test_a_control_that_comes_back_after_its_whole_wait_is_forgotten() -> None:
    page = Keypad()
    page.press("A")
    page.disabled.clear()

    assert page.press("B")[0] == WHOLE_WAIT


def test_a_slow_control_that_is_pressed_again_is_given_the_whole_wait_again() -> None:
    page = Keypad()
    page.press("A")
    page.disabled.clear()

    assert page.press("A")[0] == WHOLE_WAIT


def test_a_control_of_another_kind_is_still_given_the_whole_wait() -> None:
    page = Keypad()
    page.press("A")

    assert page.press("Terms")[0] == WHOLE_WAIT


def test_a_stop_ends_the_wait_for_a_control_with_no_more_reads() -> None:
    page = Keypad()
    pump = page.reader.pump

    def stop_after_one(seconds: float) -> None:
        pump(seconds)
        page.ex.stop.set()

    page.reader.pump = stop_after_one

    assert page.press("A")[0] == POLL
    assert page.generation == 0
