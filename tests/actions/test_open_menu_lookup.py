"""Where an open menu is looked for, and reading back the one a choice control shows.

Every test uses fakes: the accessibility tree is a dictionary whose children come back the way a
host hands them over, the pointer and the keys are recorded, and no menu, document or window of
this machine is touched.
"""
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import axtree, copyguard, host, liveapps, menus
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, FAILED, STOPPED, Executor
from runtime.safety import AllowAll, StopFlag

from tests.support.menufakes import FakeAX, FakeReader, Hands, menu_under, snap

ROW_FRAME = [100.0, 100.0, 300.0, 20.0]


class LateApp(FakeAX):
    """An app that changes its tree the second time it is asked for the app element."""

    def __init__(self, nodes: dict, on_second_look) -> None:
        super().__init__(nodes)
        self.on_second_look, self.looks = on_second_look, 0

    def app_element(self, pid: int) -> str:
        self.looks += 1
        if self.looks > 1:
            self.on_second_look()

        return super().app_element(pid)


class LateAppReader(FakeReader):
    def __init__(self, nodes: dict, on_second_look) -> None:
        self.ax = LateApp(nodes, on_second_look)


class ClickOpensTheMenu(Hands):
    """The pointer: the click puts a menu on the screen, under the point where it was made."""

    def __init__(self, on_click) -> None:
        super().__init__()
        self.on_click = on_click

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04) -> bool:
        clicked = super().click(x, y, count=count, should_stop=should_stop, button=button, settle_s=settle_s)
        self.on_click()

        return clicked


@pytest.fixture(autouse=True)
def clean_context_menu() -> Iterator[None]:
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


class FakeGuards:
    def secure_input_active(self) -> bool:
        return False


@pytest.fixture
def quiet_host() -> Iterator[None]:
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

    r = Executor(FakeReader(nodes), AllowAll(), input_device=Hands()).run(
        parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "win"]


def test_a_point_menu_is_found_through_the_keyboard_elements_holders():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedUIElement": "field"},
             "field": {"AXRole": "AXTextField", "AXParent": "box"},
             "box": {"AXRole": "AXGroup"}}
    menu_under(nodes, "box", ["Comprimir"])

    r = Executor(FakeReader(nodes), AllowAll(), input_device=Hands()).run(
        parse_line("menu #1 150 10"), snap(row()), "es")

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


def test_a_menu_is_found_far_above_a_control_that_is_deep_in_a_page():
    nodes = {"p": {"AXRole": "AXPopUpButton", "AXTitle": "Inicio", "actions": ("AXPress",), "AXParent": "g0"},
             **{f"g{depth}": {"AXRole": "AXGroup", "AXParent": f"g{depth + 1}"} for depth in range(12)},
             "g12": {"AXRole": "AXGroup"}, "app7": {"AXRole": "AXApplication"}}
    menu_under(nodes, "g12", ["9:00", "15:00"])
    reader = FakeReader(nodes)
    control = Element(id=1, role="AXPopUpButton", kind="popup", label="Inicio",
                      frame=[100.0, 100.0, 80.0, 20.0], handle="p")

    Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(control), "es")

    assert [path[0] for path, *_ in axtree._context_items(reader)] == ["9:00", "15:00"]


def test_a_menu_the_app_hangs_from_a_late_holder_is_still_found():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication"},
             "field": {"AXRole": "AXTextField", "AXParent": "box"},
             "box": {"AXRole": "AXGroup"}}

    def moves_the_menu() -> None:
        menu_under(nodes, "box", ["Cortar"])
        nodes["app7"]["AXFocusedUIElement"] = "field"

    reader = LateAppReader(nodes, moves_the_menu)

    r = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("menu #1 150 10"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "box"]


def test_a_stop_while_the_menu_of_a_choice_press_is_read_is_kept():
    nodes = {"p": {"AXRole": "AXPopUpButton", "AXTitle": "Formato", "actions": ("AXPress",)},
             "app7": {"AXRole": "AXApplication"}}
    reader = FakeReader(nodes)
    stop = StopFlag()
    reader.ax.AS.on_action[("p", "AXPress")] = stop.set
    el = Element(id=1, role="AXPopUpButton", kind="popup", label="Formato",
                 frame=[100.0, 100.0, 80.0, 20.0], handle="p")

    r = Executor(reader, AllowAll(), stop, input_device=Hands()).run(parse_line("press #1"), snap(el), "es")

    assert r.status == STOPPED and not axtree.is_context_menu_noted()


def test_a_menu_only_the_hit_test_finds_is_read_after_a_verified_click():
    nodes = {"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "actions": ()},
             "app7": {"AXRole": "AXApplication"}}
    reader = FakeReader(nodes)
    reader.ax.hit = "b"

    def opens_the_menu() -> None:
        menu_under(nodes, "popup", ["Cortar"])
        reader.ax.hit = "popup"

    el = Element(id=1, role="AXButton", kind="button", label="Archivo",
                 frame=[100.0, 100.0, 40.0, 20.0], handle="b")

    r = Executor(reader, AllowAll(), input_device=ClickOpensTheMenu(opens_the_menu)).run(
        parse_line("menu #1"), snap(el), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["b", "popup"]
    assert [path[0] for path, *_ in axtree._context_items(reader)] == ["Cortar"]


def test_a_menu_that_lists_nothing_yet_is_looked_at_until_it_does():
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"},
             "app7": {"AXRole": "AXApplication", "AXFocusedWindow": "win"},
             "win": {"AXRole": "AXWindow"}}
    menu_under(nodes, "win", [])
    reader = LateAppReader(nodes, lambda: menu_under(nodes, "win", ["Cortar"]))
    reader.ax.hit = "row"

    r = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("menu #1"), snap(row()), "es")

    assert r.status == DONE and axtree.context_menu_owners() == ["row", "win"]
    assert [path[0] for path, *_ in axtree._context_items(reader)] == ["Cortar"]


def test_a_copy_on_a_window_menu_still_checks_the_field_it_was_asked_of(quiet_host):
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


class SilentPageApp(FakeAX):
    """An app whose page answers nothing while its menu is open: only what is at a point does."""

    def __init__(self) -> None:
        super().__init__({"p": {"AXRole": "AXPopUpButton"}, "app7": {"AXRole": "AXApplication"}})
        menu_under(self.nodes, "m", ["9:00", "15:00"])
        self.nodes["i0"]["AXParent"] = "m"
        self.places: list[tuple[float, float]] = []
        self.holders_asked: list[str] = []

    def attr_raw(self, handle: str, name: str) -> object:
        if handle == "p" and name == "AXParent":
            self.holders_asked.append(handle)
        return super().attr_raw(handle, name)

    def pid_of(self, handle: str) -> int:
        return 7

    def element_at(self, pid: int, x: float, y: float) -> str:
        self.places.append((x, y))
        return "i0"


def _windows(layer: int, pid: int) -> list[dict]:
    bounds = {"X": 700.0, "Y": 100.0, "Width": 200.0, "Height": 600.0}

    return [{"kCGWindowLayer": layer, "kCGWindowOwnerPID": pid, "kCGWindowBounds": bounds}]


def test_a_menu_is_found_by_its_place_when_the_page_it_hangs_from_does_not_answer() -> None:
    app = SilentPageApp()
    reader = SimpleNamespace(ax=app, window_infos=lambda: _windows(liveapps.MENU_LAYER, 7))
    lookup = menus.MenuLookup(reader, ["p"], 7, 0.0, 0.0, lambda: False)

    assert menus.note_open_menu(lookup) == "m"
    assert app.places == [(800.0, 400.0)]


@pytest.mark.parametrize(("layer", "pid"), [(0, 7), (liveapps.MENU_LAYER, 8)])
def test_a_window_that_is_not_a_menu_of_the_app_is_not_taken_for_one(layer: int, pid: int) -> None:
    app = SilentPageApp()
    reader = SimpleNamespace(ax=app, window_infos=lambda: _windows(layer, pid))

    assert menus.note_open_menu(menus.MenuLookup(reader, ["p"], 7, 0.0, 0.0, lambda: False)) is None
    assert app.places == []


def test_a_menu_whose_window_is_gone_is_closed_even_while_it_still_answers() -> None:
    app, windows = SilentPageApp(), _windows(liveapps.MENU_LAYER, 7)
    reader = SimpleNamespace(ax=app, window_infos=lambda: windows)
    menus.note_open_menu(menus.MenuLookup(reader, ["p"], 7, 0.0, 0.0, lambda: False))

    assert [path for path, *_ in axtree._context_items(reader)] == [("9:00",), ("15:00",)]

    windows.clear()

    assert axtree._context_items(reader) == []
    assert not axtree.is_context_menu_noted()


def test_a_choice_control_is_not_asked_for_its_holders_once_its_menu_is_on_the_screen() -> None:
    app, asked = SilentPageApp(), []
    app.nodes["p"] |= {"AXTitle": "Hora", "AXParent": "page", "actions": ("AXPress",)}
    app.AS.on_action[("p", "AXPress")] = lambda: setattr(app, "holders_asked", asked)
    reader = FakeReader({})
    reader.ax, reader.window_infos = app, lambda: _windows(liveapps.MENU_LAYER, 7)
    control = Element(id=1, role="AXPopUpButton", kind="popup", label="Hora", frame=ROW_FRAME, handle="p")

    result = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(control), "es")

    assert result.status == DONE and axtree.context_menu_owners() == ["p", "m"]
    assert asked == []
