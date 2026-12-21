from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime import axtree
from runtime.snapshot import Element, Snapshot
from runtime.world.commands import commands
from vendor.opendive.mac.walk import walk_menu

APP = "com.example.notes"


class Menus:
    """An accessibility tree that can only be read: a menu cannot be opened through it."""

    ax = None

    def __init__(self, menus: dict[str, dict[str, str]]) -> None:
        self.menus = menus

    def attrs(self, handle: Sequence[str], names: Sequence[str]) -> dict[str, object]:
        if not handle:
            return {"AXRole": "AXMenuBar", "AXChildren": [(menu,) for menu in self.menus]}
        if len(handle) == 1:
            return {"AXRole": "AXMenuBarItem", "AXTitle": handle[0], "AXChildren": [(*handle, "")]}
        if len(handle) == 2:
            return {"AXRole": "AXMenu", "AXChildren": [(*handle, item) for item in self.menus[handle[0]]]}

        return {"AXRole": "AXMenuItem", "AXTitle": handle[2], "AXMenuItemCmdChar": self.menus[handle[0]][handle[2]],
                "AXMenuItemCmdModifiers": 0}

    def menu_tree(self, pid: int, limits: object = None) -> tuple[dict, dict]:
        return walk_menu(self, (), keep_handles=True)


def screen(*items: tuple[str, str], window: str = "") -> Snapshot:
    elements = [Element(number, "AXMenuItem", "menu", label, shortcut=shortcut)
                for number, (label, shortcut) in enumerate(items, start=1)]

    return Snapshot({"bundle_id": APP, "name": "Notes", "pid": 7}, window, elements)


def test_closed_menus_are_read_without_opening_any() -> None:
    axtree.forget_menus()
    menus = Menus({"File": {"New Note": "n", "Export": ""}, "View": {"Zoom": "+"}})

    elements, _ = axtree.menu_elements(menus, 7, "", 1)

    assert commands(Snapshot({"bundle_id": APP}, elements=elements), APP) == {
        "File > New Note": "cmd+n", "View > Zoom": "cmd++"}


@pytest.mark.parametrize(("label", "shortcut"), [
    ("File > Open Recent > Holidays", ""),               # history, recent files and windows have no shortcut
    ("Window > Chat with Ana", "cmd+1"),
    ("Window > Holidays", "cmd+j"),                      # the window in front
    ("Edit > Undo Rename of “Taxes”", "cmd+z"),
    ("Edit > Undo «Taxes»", "cmd+z"),
    ("File > Print taxes.pdf", "cmd+p"),
    ("Accounts > ana@example.com", "cmd+j"),
    ("File > {name}", "cmd+j"),
    ("Notes > Hide Notes", "cmd+h"),                     # every request that names the app would find it
    ("Edit > Left", "cmd+\uf702"),
    ("File > Delete", "cmd+d"),
    ("File", "cmd+f"),
])
def test_what_may_be_of_the_user_or_carries_a_risk_is_not_kept(label: str, shortcut: str) -> None:
    kept = commands(screen(("File > New Note", "cmd+n"), (label, shortcut), window="Holidays"), APP)

    assert kept == {"File > New Note": "cmd+n"}


def test_the_menus_of_another_app_are_not_taken_for_those_of_this_one() -> None:
    assert commands(screen(("File > New Note", "cmd+n")), "com.example.other") == {}
