from __future__ import annotations

from typing import TYPE_CHECKING

from runtime import layout

if TYPE_CHECKING:
    from tests.conftest import _FixedKeyboardLayout


class _EmptyLayout:
    def active_keymap(self) -> dict[str, layout.Stroke]:
        return {}


def test_the_injected_layout_maps_us_keys() -> None:
    assert layout.resolve("a") == layout.Stroke(layout.KEYCODES["a"], ())
    assert layout.resolve("L") == layout.Stroke(layout.KEYCODES["l"], ("shift",))
    assert layout.resolve("!") == layout.Stroke(layout.KEYCODES["1"], ("shift",))
    assert layout.resolve("ñ") is None


def test_the_injected_layout_is_the_selected_source(layout_guard: _FixedKeyboardLayout) -> None:
    reads_before = layout_guard.reads

    layout.resolve("l")

    assert layout_guard.reads == reads_before + 1


def test_a_test_can_override_the_layout_and_restore_the_default() -> None:
    layout.use(_EmptyLayout())

    assert layout.resolve("a") is None

    layout.use(None)


def test_the_layout_guard_is_reinstalled_after_a_test_restores_the_default(
    layout_guard: _FixedKeyboardLayout,
) -> None:
    reads_before = layout_guard.reads

    assert layout.resolve("a") == layout.Stroke(layout.KEYCODES["a"], ())
    assert layout_guard.reads == reads_before + 1
