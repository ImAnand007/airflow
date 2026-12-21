"""Where an open menu is looked for, and reading back the one a choice control shows.

Every test uses fakes: the accessibility tree is a dictionary whose children come back the way a
host hands them over, the pointer and the keys are recorded, and no menu, document or window of
this machine is touched.
"""
import pytest

from runtime import axtree, keys
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll

from tests.actions.test_point_menu import FakeReader, Hands, item, snap

ROW_FRAME = [100.0, 100.0, 300.0, 20.0]


@pytest.fixture
def hands(monkeypatch):
    h = Hands()
    monkeypatch.setattr(keys, "press", h.press)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    monkeypatch.setattr("runtime.executor.MENU_WAIT_S", 0.0)
    axtree.forget_context_menu()
    yield h
    axtree.forget_context_menu()


def menu_of(nodes, owner, titles):
    """A menu of `titles` hanging from `owner`, the way an app shows it."""
    items = [f"i{index}" for index in range(len(titles))]
    nodes[owner] = {**nodes.get(owner, {}), "AXChildren": ["m"]}
    nodes["m"] = {"AXRole": "AXMenu", "AXChildren": items}
    for handle, title in zip(items, titles):
        nodes[handle] = item(title)


def row():
    return Element(id=1, role="AXRow", kind="row", label="informe.txt", frame=ROW_FRAME, handle="row")


def test_a_point_menu_is_found_through_the_target_window(hands):
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedWindow": "win"},
             "win": {"AXRole": "AXWindow"}}
    menu_of(nodes, "win", ["Comprimir"])

    r = Executor(FakeReader(nodes), AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree._CONTEXT == {"owner": "win"}


def test_a_point_menu_is_found_through_the_keyboard_elements_holders(hands):
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextField", "AXParent": "box"},
             "box": {"AXRole": "AXGroup"}}
    menu_of(nodes, "box", ["Comprimir"])

    r = Executor(FakeReader(nodes), AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree._CONTEXT == {"owner": "box"}


def test_a_point_menu_is_found_by_a_hit_test_at_the_click(hands):
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication"}}
    menu_of(nodes, "m", ["Comprimir"])
    nodes["i0"]["AXParent"] = "m"
    reader = FakeReader(nodes)
    reader.ax.hit = "i0"

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree._CONTEXT == {"owner": "m"}


def test_a_press_on_a_choice_control_reads_its_menu_back(hands):
    nodes = {"p": {"AXRole": "AXPopUpButton", "AXTitle": "Formato", "actions": ("AXPress",)},
             "app7": {"AXRole": "AXApplication"}}
    menu_of(nodes, "p", ["PDF", "PNG"])
    reader = FakeReader(nodes)
    el = Element(id=1, role="AXPopUpButton", kind="popup", label="Formato",
                 frame=[100.0, 100.0, 80.0, 20.0], handle="p")

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("press #1"), snap(el), "es")

    assert r.status == DONE and axtree._CONTEXT == {"owner": "p"}
    assert [path[0] for path, *_ in axtree._context_items(reader)] == ["PDF", "PNG"]
