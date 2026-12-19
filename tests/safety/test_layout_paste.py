from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

from runtime import keys, layout, pasteguard, safety
from runtime.actions import Action
from runtime.axtree import Element, Snapshot

if TYPE_CHECKING:
    from tests.conftest import _FixedKeyboardLayout


class CyrillicLayout:
    def active_keymap(self) -> dict[str, layout.Stroke]:
        """Return non-Latin characters on the physical keys the tests use."""
        return {
            "м": layout.Stroke(layout.KEYCODES["v"], ()),
            "с": layout.Stroke(layout.KEYCODES["c"], ()),
            "ф": layout.Stroke(layout.KEYCODES["a"], ()),
        }


@pytest.fixture
def cyrillic_layout(layout_guard: _FixedKeyboardLayout) -> Iterator[CyrillicLayout]:
    keyboard = CyrillicLayout()
    layout.use(keyboard)
    keys.acting_on(None)
    try:
        yield keyboard
    finally:
        layout.use(layout_guard)
        keys.acting_on(None)


def _screen(*elements: Element, bundle: str = "com.apple.Notes") -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 1}, elements=list(elements))


def _secure_field() -> Element:
    return Element(1, "AXTextField", "securefield", "Password", focused=True, secure=True)


@pytest.mark.parametrize("combo", ["cmd+v", "command+v", "CMD + V", "cmd+cmd+v"])
def test_literal_paste_aliases_stay_paste_keys_on_a_remapped_layout(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    assert safety.is_paste_key(combo)


@pytest.mark.parametrize("combo", ["cmd+м", "command+м", "CMD + М", "cmd+cmd+м", "cmd + м"])
def test_non_latin_keys_resolved_to_command_v_are_paste_keys(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    assert safety.is_paste_key(combo)


@pytest.mark.parametrize("combo", [
    "м", "ctrl+м", "option+м", "cmd+shift+м", "cmd+alt+м", "cmd+с", "cmd+ф",
    "cmd+с+м", "c+cmd", "cmd+", "cmd+space",
])
def test_commands_that_do_not_resolve_to_command_v_are_not_paste_keys(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    assert not safety.is_paste_key(combo)


def test_non_latin_keys_are_not_paste_keys_for_hardware_input(cyrillic_layout: CyrillicLayout) -> None:
    keys.acting_on("com.apple.ScreenContinuity")

    assert not safety.is_paste_key("cmd+м")


def test_a_resolved_paste_key_in_a_secure_field_asks_as_credentials(cyrillic_layout: CyrillicLayout) -> None:
    risk = safety.classify(Action("key", text="cmd+м"), _screen(_secure_field()))

    assert risk is not None
    assert risk.kind == "credentials"


def test_a_resolved_paste_key_in_a_terminal_asks_as_terminal(cyrillic_layout: CyrillicLayout) -> None:
    risk = safety.classify(Action("key", text="cmd+м"), _screen(bundle="com.apple.Terminal"))

    assert risk is not None
    assert risk.kind == "terminal"


@pytest.mark.parametrize("combo", ["cmd+с", "cmd+shift+м", "ctrl+м", "cmd+ф"])
def test_resolved_non_paste_commands_keep_ordinary_classification(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    risk = safety.classify(Action("key", text=combo), _screen(_secure_field()))

    assert risk is None


def test_other_risky_keys_keep_their_classification_on_a_remapped_layout(
    cyrillic_layout: CyrillicLayout,
) -> None:
    field = Element(1, "AXTextField", "textfield", "Subject", focused=True)
    risk = safety.classify(Action("key", text="cmd+backspace"), _screen(field))

    assert risk is not None
    assert risk.kind == "delete"


def test_a_resolved_paste_key_is_a_paste_action(cyrillic_layout: CyrillicLayout) -> None:
    assert pasteguard.is_paste_action(Action("key", text="cmd+м"))


def test_a_resolved_non_paste_key_is_not_a_paste_action(cyrillic_layout: CyrillicLayout) -> None:
    assert not pasteguard.is_paste_action(Action("key", text="cmd+с"))
