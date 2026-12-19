from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest
from tests.safety.test_copy_protection import FakeAX, FakeHost, FakeReader, KeyProbeExecutor, focused_nodes, snapshot

from runtime import copyguard, host, keys, layout
from runtime.actions import parse_line
from runtime.executor import FAILED

if TYPE_CHECKING:
    from tests.conftest import _FixedKeyboardLayout


class RussianLayout:
    def active_keymap(self) -> dict[str, layout.Stroke]:
        """Return the non-Latin physical keys used by the tests."""
        return {
            "с": layout.Stroke(layout.KEYCODES["c"], ()),
            "ч": layout.Stroke(layout.KEYCODES["x"], ()),
            "ф": layout.Stroke(layout.KEYCODES["a"], ()),
        }


@pytest.fixture
def russian_layout(layout_guard: _FixedKeyboardLayout) -> Iterator[RussianLayout]:
    keyboard = RussianLayout()
    layout.use(keyboard)
    try:
        yield keyboard
    finally:
        layout.use(layout_guard)
        keys.acting_on(None)


@pytest.fixture(autouse=True)
def fake_host() -> Iterator[None]:
    host.set_host(FakeHost({"active": False, "error": None}))
    yield
    host.set_host(None)


@pytest.mark.parametrize("combo", [
    "cmd+с", "command+с", "cmd+ч", "command+Ч", "cmd+cmd+с", "cmd + с", "cmd++ч",
])
def test_non_latin_shortcuts_that_emit_cmd_c_or_cmd_x_are_keyboard_copies(
    russian_layout: RussianLayout, combo: str
) -> None:
    assert copyguard.is_keyboard_copy(parse_line("key " + combo))


@pytest.mark.parametrize("combo", [
    "с", "ctrl+с", "option+ч", "cmd+shift+с", "cmd+alt+ч", "cmd+ф", "cmd+с+ч",
    "c+cmd", "cmd+", "cmd+space",
])
def test_shortcuts_that_do_not_emit_exact_cmd_c_or_cmd_x_are_not_keyboard_copies(
    russian_layout: RussianLayout, combo: str
) -> None:
    assert not copyguard.is_keyboard_copy(parse_line("key " + combo))


def test_us_shortcuts_remain_keyboard_copies() -> None:
    assert copyguard.is_keyboard_copy(parse_line("key cmd+c"))
    assert copyguard.is_keyboard_copy(parse_line("key command+x"))


def test_literal_copy_shortcuts_remain_keyboard_copies_on_a_remapped_layout(
    russian_layout: RussianLayout,
) -> None:
    assert copyguard.is_keyboard_copy(parse_line("key cmd+c"))
    assert copyguard.is_keyboard_copy(parse_line("key cmd+x"))


def test_hardware_input_rejects_a_non_latin_copy_shortcut(russian_layout: RussianLayout) -> None:
    keys.acting_on("com.apple.ScreenContinuity")
    action = parse_line("key cmd+с")

    assert not copyguard.is_keyboard_copy(action)

    with pytest.raises(keys.KeyError_):
        keys.press(action.text or "")


def test_secure_focus_refuses_a_non_latin_copy_shortcut(russian_layout: RussianLayout) -> None:
    nodes = focused_nodes("PIN", AXSubrole="AXSecureTextField")
    executor = KeyProbeExecutor(FakeReader(FakeAX(nodes)))

    result = executor.run(parse_line("key cmd+с"), snapshot(), "en")

    assert (result.status, result.detail, executor.presses) == (FAILED, copyguard.COPY_REFUSAL, [])
