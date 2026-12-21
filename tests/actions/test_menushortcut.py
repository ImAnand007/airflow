from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import target as command_target
from runtime.actions import parse_line
from runtime.menushortcut import DISABLED
from runtime.result import DONE
from runtime.snapshot import Element, Snapshot

from .test_appkeys import APP, Quiet
from .test_target_real_host import wrapped


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


def _item(identifier: int, enabled: bool, shortcut: str = "cmd+shift+n") -> Element:
    return Element(identifier, "AXMenuItem", "menu", "File > New Folder", enabled=enabled, shortcut=shortcut, handle="m")


@pytest.mark.parametrize(("items", "is_told"), [
    ((_item(1, False),), True),
    ((_item(1, False, "shift+cmd+n"),), True),
    ((_item(1, True),), False),
    ((_item(1, False), _item(2, True)), False),
    ((_item(1, False, "cmd+n"),), False),
    ((), False),
], ids=["disabled", "other order", "enabled", "one enabled", "another command", "no command"])
def test_a_combo_whose_command_is_disabled_says_so(items: tuple[Element, ...], is_told: bool) -> None:
    keys = Quiet(wrapped(front=APP, running=[APP]))

    result = keys.run(parse_line("key cmd+shift+n"), Snapshot(app=dict(APP), window="Recents", elements=list(items)), "en")

    assert result.status == DONE and keys.pressed == ["cmd+shift+n"]
    assert (DISABLED.format(name="File > New Folder") in result.detail) is is_told
