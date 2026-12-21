"""A menu a secondary click at a point shows (`menu #N x y`) is read like an element's own menu.

Every test uses fakes: the accessibility tree is a dictionary whose children come back the way a
host hands them over (walkable and countable, not a list), the pointer and the keys are recorded,
and no menu, document or window of this machine is touched.
"""
import pytest

from runtime import axtree, keys
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.safety import AllowAll, StopFlag

from tests.support.menufakes import FakeReader, Hands, button, menu_under, row, snap


@pytest.fixture
def hands(monkeypatch):
    h = Hands()
    monkeypatch.setattr(keys, "press", h.press)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    monkeypatch.setattr("runtime.executor.MENU_WAIT_S", 0.0)
    axtree.forget_context_menu()
    yield h
    axtree.forget_context_menu()


# ---- a menu a point click shows ---------------------------------------------------------------

def test_a_point_menu_is_noted_when_the_app_holds_it(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "app7", ["Comprimir"])
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == DONE and r.detail == "its menu is open" and r.fallback == "pixel"
    assert hands.clicks == [(250.0, 110.0, "right")]
    assert axtree.context_menu_owners() == ["row", "app7"]


def test_the_items_of_a_point_opened_menu_are_the_next_turns_lines(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "app7", ["Comprimir", "Renombrar"])
    reader = FakeReader(nodes)

    Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert [(path[0], handle) for path, handle, *_ in axtree._context_items(reader)] == [
        ("Comprimir", "i0"), ("Renombrar", "i1")]


def test_a_point_menu_is_noted_when_the_keyboard_element_holds_it(hands):
    nodes = {}
    el = row(nodes)
    menu_under(nodes, "list", ["Duplicar"])
    nodes["app7"] = {"AXRole": "AXApplication", "AXChildren": [], "AXFocusedUIElement": "list"}
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 10 10"), snap(el), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "list"]


def test_a_point_menu_that_cannot_be_read_is_still_done(hands):
    nodes = {}
    el = row(nodes)
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == DONE and r.detail == "no readable menu appeared"
    assert hands.clicks == [(250.0, 110.0, "right")]
    assert hands.presses == []
    assert not axtree._CONTEXT


def test_a_stopped_point_menu_touches_nothing(hands):
    nodes = {}
    el = row(nodes)
    stop = StopFlag()
    stop.set()
    reader = FakeReader(nodes)

    r = Executor(reader, AllowAll(), stop, input_device=hands).run(parse_line("menu #1 150 10"), snap(el), "es")

    assert r.status == STOPPED and hands.clicks == [] and not axtree._CONTEXT


# ---- one path for the element form too --------------------------------------------------------

def test_an_element_menu_the_app_holds_is_read_through_the_same_path(hands):
    nodes = {}
    el = button(nodes)
    menu_under(nodes, "app7", ["Comprimir"])
    reader = FakeReader(nodes)
    reader.ax.hit = "b"

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")

    assert r.status == DONE and r.fallback == "pixel"
    assert hands.clicks == [(120.0, 110.0, "right")]
    assert axtree.context_menu_owners() == ["b", "app7"]


def test_an_element_menu_that_cannot_be_read_is_closed_and_points_at_the_menu_bar(hands):
    nodes = {}
    el = button(nodes)
    reader = FakeReader(nodes)
    reader.ax.hit = "b"

    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")

    assert r.status == FAILED and "menu bar" in r.detail and hands.presses == ["escape"]
