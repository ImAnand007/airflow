from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

from runtime import keys, layout, safety
from runtime.clipboard_shortcuts import is_command_shortcut, matches_label, normalized_keys

if TYPE_CHECKING:
    from tests.conftest import _FixedKeyboardLayout


class CyrillicLayout:
    def active_keymap(self) -> dict[str, layout.Stroke]:
        """Return non-Latin characters on the physical keys the tests use."""
        return {
            "с": layout.Stroke(layout.KEYCODES["c"], ()),
            "ч": layout.Stroke(layout.KEYCODES["x"], ()),
            "м": layout.Stroke(layout.KEYCODES["v"], ()),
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


@pytest.mark.parametrize(("combo", "expected"), [
    ("Command + Option + Return", "alt+cmd+enter"),
    ("CMD+del", "cmd+delete"),
    ("Cmd + Backspace", "cmd+delete"),
    ("cmd+cmd+V", "cmd+v"),
    ("c+cmd", "cmd+c"),
    ("", ""),
])
def test_normalized_keys_folds_aliases_duplicates_and_spacing(combo: str, expected: str) -> None:
    assert normalized_keys(combo) == expected


@pytest.mark.parametrize("combo", [
    "cmd+c", "cmd+x", "command+c", "CMD + C", "cmd+cmd+c", "cmd+с", "command+Ч",
])
def test_command_letter_shortcuts_include_aliases_and_remapped_keys(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    assert is_command_shortcut(combo, frozenset({"c", "x"}))


@pytest.mark.parametrize("combo", [
    "c", "shift+c", "cmd+shift+c", "option+c", "cmd+ф", "cmd+м", "c+cmd",
    "cmd+", "cmd+space", "cmd+с+ч",
])
def test_commands_that_do_not_emit_command_with_a_literal_key_are_rejected(
    cyrillic_layout: CyrillicLayout, combo: str
) -> None:
    assert not is_command_shortcut(combo, frozenset({"c", "x"}))


def test_hardware_input_accepts_literal_shortcuts_and_rejects_remapped_keys(
    cyrillic_layout: CyrillicLayout
) -> None:
    keys.acting_on("com.apple.ScreenContinuity")

    assert is_command_shortcut("cmd+c", frozenset({"c", "x"}))
    assert not is_command_shortcut("cmd+с", frozenset({"c", "x"}))


def test_literal_paste_key_remains_available_on_a_remapped_layout(
    cyrillic_layout: CyrillicLayout
) -> None:
    assert is_command_shortcut("cmd+v", frozenset({"v"}))
    assert is_command_shortcut("command+м", frozenset({"v"}))
    assert not is_command_shortcut("cmd+с", frozenset({"v"}))


@pytest.mark.parametrize(("label", "pack_key"), [
    ("Copy", "clipboard_labels"),
    ("Edit > Copy", "clipboard_labels"),
    ("Edición > Cortar", "clipboard_labels"),
    ("Co\u200bpy", "clipboard_labels"),
    ("  Edit  >  Paste  ", "paste_labels"),
    ("Editar > Pegar", "paste_labels"),
])
def test_matches_label_folds_menu_paths_and_ignores_format_characters(
    label: str, pack_key: str
) -> None:
    assert matches_label(label, pack_key)


@pytest.mark.parametrize(("label", "pack_key"), [
    ("", "clipboard_labels"),
    ("   ", "clipboard_labels"),
    ("Copy link", "clipboard_labels"),
    ("Paste", "clipboard_labels"),
    ("Paste link", "paste_labels"),
    ("Pegar enlace", "paste_labels"),
])
def test_labels_that_merely_contain_a_command_are_not_matched(label: str, pack_key: str) -> None:
    assert not matches_label(label, pack_key)


def test_safety_keeps_public_key_aliases() -> None:
    assert safety.normalized_keys("Command+Return") == "cmd+enter"
    assert safety.is_paste_key("command+v")
