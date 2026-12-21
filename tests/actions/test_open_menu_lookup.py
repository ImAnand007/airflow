"""Where an open menu is looked for, and reading back the one a choice control shows.

Every test uses fakes: the accessibility tree is a dictionary whose children come back the way a
host hands them over, the pointer and the keys are recorded, and no menu, document or window of
this machine is touched.
"""
from types import SimpleNamespace

import pytest

from runtime import axtree, copyguard, host
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, FAILED, Executor
from runtime.safety import AllowAll

from tests.support.menufakes import FakeAX, FakeReader, Hands, menu_under, snap

ROW_FRAME = [100.0, 100.0, 300.0, 20.0]


class MovesTheHolder(FakeAX):
    """An app that hangs its menu from another holder once it has been asked for the app twice."""

    def __init__(self, nodes: dict, holder: str) -> None:
        super().__init__(nodes)
        self.holder, self.looks = holder, 0

    def app_element(self, pid: int) -> str:
        self.looks += 1
        if self.looks > 1:
            menu_under(self.nodes, self.holder, ["Cortar"])
            self.nodes["app7"]["AXFocusedUIElement"] = "field"

        return super().app_element(pid)


class LateMenuReader(FakeReader):
    def __init__(self, nodes: dict, holder: str) -> None:
        self.ax = MovesTheHolder(nodes, holder)


@pytest.fixture(autouse=True)
def clean_context_menu():
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


@pytest.fixture
def quiet_host():
    host.set_host(SimpleNamespace(guards=FakeGuards()))
    yield
    host.set_host(None)


def row() -> Element:
    return Element(id=1, role="AXRow", kind="row", label="informe.txt", frame=ROW_FRAME, handle="row")


def test_a_point_menu_is_found_through_the_target_window():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedWindow": "win"},
             "win": {"AXRole": "AXWindow"}}
    menu_under(nodes, "win", ["Comprimir"])

    r = Executor(FakeReader(nodes), AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "win"]


def test_a_point_menu_is_found_through_the_keyboard_elements_holders():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextField", "AXParent": "box"},
             "box": {"AXRole": "AXGroup"}}
    menu_under(nodes, "box", ["Comprimir"])

    r = Executor(FakeReader(nodes), AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "box"]


def test_a_point_menu_is_found_by_a_hit_test_at_the_click():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication"}}
    menu_under(nodes, "m", ["Comprimir"])
    nodes["i0"]["AXParent"] = "m"
    reader = FakeReader(nodes)
    reader.ax.hit = "i0"

    r = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "m"]


def test_a_press_on_a_choice_control_reads_its_menu_back():
    nodes = {"p": {"AXRole": "AXPopUpButton", "AXTitle": "Formato", "actions": ("AXPress",)},
             "app7": {"AXRole": "AXApplication"}}
    menu_under(nodes, "p", ["PDF", "PNG"])
    reader = FakeReader(nodes)
    el = Element(id=1, role="AXPopUpButton", kind="popup", label="Formato",
                 frame=[100.0, 100.0, 80.0, 20.0], handle="p")

    r = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(el), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["p", "p"]
    assert [path[0] for path, *_ in axtree._context_items(reader)] == ["PDF", "PNG"]


def test_a_menu_the_app_hangs_from_a_late_holder_is_still_found():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication"},
             "field": {"AXRole": "AXTextField", "AXParent": "box"},
             "box": {"AXRole": "AXGroup"}}
    reader = LateMenuReader(nodes, "box")

    r = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "box"]


def test_a_copy_on_a_menu_a_window_shows_keeps_the_field_it_was_asked_of(quiet_host):
    nodes = {"f": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "PIN", "AXParent": "win"},
             "win": {"AXRole": "AXWindow"},
             "app7": {"AXRole": "AXApplication", "AXFocusedUIElement": "i0"}}
    menu_under(nodes, "win", ["Copy"])
    reader = FakeReader(nodes)
    field = Element(id=1, role="AXTextField", kind="field", label="PIN", subrole="AXSecureTextField",
                    secure=True, frame=[100.0, 100.0, 200.0, 20.0], handle="f")

    opened = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(field), "es")
    copy_item = Element(id=1, role="AXMenuItem", kind="menuitem", label="Copy", handle="i0", region="context")
    copied = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(copy_item), "en")

    assert opened.status == DONE and axtree.context_menu_owners() == ["f", "win"]
    assert (copied.status, copied.detail) == (FAILED, copyguard.COPY_REFUSAL)
