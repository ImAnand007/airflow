from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree, controlaction, livecontrol
from runtime.actions import parse_line
from runtime.executor import DONE, STALE, Executor
from runtime.keyboardfield import unlisted
from runtime.safety import AllowAll

from tests.support.axfakes import FakeReader
from tests.support.menufakes import FakeAX, Hands

FRAME = [20, 40, 80, 20]
PID = 41


@pytest.fixture(autouse=True)
def no_menu_is_kept() -> Iterator[None]:
    axtree.forget_menus()
    yield
    axtree.forget_menus()


def window_with(control: dict[str, object]) -> FakeAX:
    return FakeAX({
        f"app{PID}": {"AXRole": "AXApplication", "AXFocusedWindow": "window", "AXMenuBar": "bar"},
        "window": {"AXRole": "AXWindow", "AXTitle": "Chats", "AXFrame": [0, 0, 600, 400], "AXChildren": ["control"]},
        "control": {"AXFrame": FRAME, "AXEnabled": True, "AXParent": "window", **control},
        "bar": {"AXRole": "AXMenuBar", "AXChildren": ["file"]},
        "file": {"AXRole": "AXMenuBarItem", "AXTitle": "\u200eArchivo", "AXChildren": ["new"]},
        "new": {"AXRole": "AXMenuItem", "AXTitle": "\u200eNuevo chat", "AXEnabled": True}})


@pytest.mark.parametrize(("name", "label"), [
    ("\u200eAjustes", "Ajustes"), ("\u200fإعدادات", "إعدادات"), ("\u2068Franco\u2069 y tú", "Franco y tú"),
    ("\ufeff設定", "設定")])
@pytest.mark.parametrize("attribute", ["AXTitle", "AXDescription", "AXHelp"])
def test_a_control_whose_name_carries_direction_marks_is_pressed(name: str, label: str, attribute: str) -> None:
    accessibility = window_with({"AXRole": "AXButton", attribute: name})
    reader = FakeReader(accessibility)
    screen = axtree.capture(reader, menus=False)

    pressed = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), screen, "es")

    assert screen.get(1).label == label
    assert pressed.status == DONE and ("control", "AXPress") in accessibility.AS.performed


def test_a_control_that_took_another_name_is_still_refused() -> None:
    accessibility = window_with({"AXRole": "AXButton", "AXTitle": "\u200eResponder"})
    reader = FakeReader(accessibility)
    screen = axtree.capture(reader, menus=False)
    accessibility.nodes["control"]["AXTitle"] = "\u200eEliminar"

    pressed = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), screen, "es")

    assert pressed.status == STALE and not accessibility.AS.performed


def test_a_menu_item_is_listed_without_marks_and_is_still_itself() -> None:
    accessibility = window_with({"AXRole": "AXButton", "AXTitle": "Ajustes"})

    screen = axtree.capture(FakeReader(accessibility))
    item = next(element for element in screen.elements if element.kind == "menu")

    assert item.label == "Archivo > Nuevo chat"
    assert livecontrol.still_same(accessibility, item)


@pytest.mark.parametrize("name", ["\u200eEscribí un mensaje", "Escribí\nun  mensaje", "mensaje " * 15])
def test_a_field_the_window_did_not_list_is_still_itself(name: str) -> None:
    accessibility = window_with({"AXRole": "AXTextField", "AXDescription": name})

    listed = unlisted(accessibility, "control", [], frozenset())
    named = controlaction.named_live_element(accessibility, "control", [])

    assert [livecontrol.still_same(accessibility, field) for field in (*listed, named)] == [True, True]
