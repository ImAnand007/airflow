from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree, menucontrols, menus
from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll
from runtime.snapshot import Element
from tests.support.keyfakes import Keyboard
from tests.support.menufakes import FakeReader, Hands, item, snap

COLOR_FRAME = [40.0, 80.0, 20.0, 20.0]


@pytest.fixture(autouse=True)
def clean_context_menu() -> Iterator[None]:
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


def page(*menus: str, **nodes: dict) -> dict:
    """A page that draws its menu bar and, beside it, the menus that are open."""
    return {"app7": {"AXRole": "AXApplication"},
            "page": {"AXRole": "AXWebArea", "AXChildren": ["bar", *menus]},
            "bar": {"AXRole": "AXMenuBar", "AXChildren": ["insert"], "AXParent": "page"},
            "insert": item("Insertar", AXParent="bar", actions=("AXPress",)), **nodes}


def header(**attributes: object) -> Element:
    return Element(1, "AXMenuItem", "menu", "Insertar", handle="insert", frame=[200.0, 40.0, 60.0, 20.0],
                   **{"in_web": True, **attributes})


def menu(*handles: str) -> dict:
    return {"AXRole": "AXMenu", "AXChildren": list(handles), "AXParent": "page"}


def names(reader: FakeReader) -> list[str]:
    return [path[0] for path, *_ in axtree._context_items(reader)]


@pytest.mark.parametrize(("in_web", "is_read"), [(True, True), (False, False)])
def test_a_press_on_a_header_of_the_menu_bar_a_page_draws_reads_its_menu_back(in_web: bool, is_read: bool) -> None:
    reader = FakeReader(page())
    reader.ax.AS.on_action[("insert", "AXPress")] = lambda: reader.ax.nodes.update(
        page("m", m=menu("rows"), rows=item("Filas ►")))

    result = Executor(reader, AllowAll(), input_device=Hands()).run(
        parse_line("press #1"), snap(header(in_web=in_web)), "es")

    assert result.status == DONE
    assert names(reader) == (["Filas ►"] if is_read else [])


@pytest.mark.parametrize("owner", ["page", "m"])
def test_a_submenu_a_page_draws_beside_its_menu_is_listed_with_it(owner: str) -> None:
    reader = FakeReader(page("m", "sub", m=menu("rows"), rows=item("Filas ►"), sub=menu("above"),
                             above=item("Insertar 1 fila encima")))
    axtree.note_context_menu(owner)

    assert names(reader) == ["Filas ►", "Insertar 1 fila encima"]


@pytest.mark.parametrize(("announced", "waits_for_it"), [
    ({}, False), ({"AXHasPopup": False}, False), ({"AXHasPopup": True}, True), ({"AXExpanded": False}, True)])
def test_a_menu_that_is_slow_to_open_is_waited_for_when_its_header_announces_it(
        announced: dict[str, bool], waits_for_it: bool) -> None:
    reader = FakeReader(page())
    reader.ax.nodes["insert"].update(announced)

    lookup = menus.for_press(menus.MenuLookup(reader, ["insert"], 7, 5.0, 0.0, lambda: False), header())

    assert lookup is not None and lookup.wait_s == (5.0 if waits_for_it else menus.UNANNOUNCED_WAIT_S)


def test_the_menu_of_a_header_is_looked_for_at_once() -> None:
    reader = FakeReader(page())
    lookup = menus.for_press(menus.MenuLookup(reader, ["insert"], 7, 0.0, 0.0, lambda: False), header())
    reader.ax.nodes.update(page("m", m=menu("rows"), rows=item("Filas")))

    assert lookup is not None and menus.note_open_menu(lookup) == "page"


@pytest.mark.parametrize("holder", ["bar", "insert", "page"])
@pytest.mark.parametrize("opens_another", [False, True])
def test_a_menu_that_is_always_in_a_page_is_not_the_one_a_press_opens(holder: str, opens_another: bool) -> None:
    kept = page(m=menu("shoes"), shoes=item("Zapatos"))
    kept[holder]["AXChildren"] = [*kept[holder].get("AXChildren", ()), "m"]
    opened = {**kept, "page": {**kept["page"], "AXChildren": [*kept["page"]["AXChildren"], "new"]},
              "new": menu("rows"), "rows": item("Filas")}
    reader = FakeReader(kept)
    reader.ax.AS.on_action[("insert", "AXPress")] = lambda: reader.ax.nodes.update(opened if opens_another else {})

    result = Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(header()), "es")

    assert result.status == DONE
    assert names(reader) == (["Filas"] if opens_another else [])


@pytest.mark.parametrize(("line", "left", "listed"), [
    ("key escape", ["m", "sub"], []), ("key escape", ["m"], ["Filas"]), ("key down", ["m", "sub"], ["Filas", "Encima"])])
def test_a_menu_that_escape_leaves_as_it_was_no_longer_stands_for_the_page(
        line: str, left: list[str], listed: list[str]) -> None:
    nodes = {"rows": item("Filas"), "above": item("Encima"), "m": menu("rows"), "sub": menu("above")}
    reader = FakeReader(page("m", "sub", **nodes))
    axtree.note_context_menu("page")
    before = names(reader)

    result = Keyboard(reader).run(parse_line(line), snap(), "es")
    reader.ax.nodes.update(page(*left, **nodes))

    assert result.status == DONE and before == ["Filas", "Encima"]
    assert names(reader) == listed and axtree.is_context_menu_noted() is bool(listed)


def test_a_menu_opened_again_right_after_escape_closed_it_is_listed() -> None:
    reader = FakeReader(page("m", m=menu("rows"), rows=item("Filas")))
    axtree.note_context_menu("page")
    names(reader)

    axtree.note_key("escape")
    axtree.note_context_menu("page")

    assert names(reader) == ["Filas"]


def test_the_items_a_page_puts_in_a_group_or_in_a_submenu_among_them_are_listed_in_their_place() -> None:
    reader = FakeReader(page())
    opened = page("m", m=menu("density", "zoom", "sizes"), zoom=item("Zoom"), fit=item("Ajustar"),
                  density={"AXRole": "AXGroup", "AXChildren": ["compact", "roomy"]},
                  compact=item("Compacta"), roomy=item("Cómoda"), sizes=menu("fit", "bigger"),
                  bigger={"AXRole": "AXButton", "AXTitle": "Más grande"})
    reader.ax.AS.on_action[("insert", "AXPress")] = lambda: reader.ax.nodes.update(opened)

    Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(header()), "es")

    assert names(reader) == ["Compacta", "Cómoda", "Zoom", "Ajustar"]
    assert [control.label for control in menucontrols.listed(reader.ax, ["m"], 1)] == ["Más grande"]


def test_a_menu_whose_items_are_all_in_groups_is_read_back() -> None:
    reader = FakeReader(page())
    reader.ax.AS.on_action[("insert", "AXPress")] = lambda: reader.ax.nodes.update(
        page("m", m=menu("density"), density={"AXRole": "AXGroup", "AXChildren": ["compact"]}, compact=item("Compacta")))

    Executor(reader, AllowAll(), input_device=Hands()).run(parse_line("press #1"), snap(header()), "es")

    assert names(reader) == ["Compacta"]


def test_the_colours_of_a_palette_in_a_menu_are_listed_with_their_place() -> None:
    nodes = page("m", m=menu("colors", "rules"), rules=item("Formato condicional"),
                 colors={"AXRole": "AXGroup", "AXChildren": ["yellow", "unnamed", "caption"]},
                 yellow={"AXRole": "AXCheckBox", "AXDescription": "amarillo", "AXValue": 1, "AXFrame": COLOR_FRAME},
                 unnamed={"AXRole": "AXButton"}, caption={"AXRole": "AXStaticText", "AXTitle": "Estándar"})

    listed = menucontrols.listed(FakeReader(nodes).ax, ["m"], 5)

    assert [element.line(values=True) for element in listed] == ['#5 checkbox "amarillo" checked']
    assert listed[0].handle == "yellow" and listed[0].frame == COLOR_FRAME


def test_the_controls_of_a_menu_are_counted_no_further_than_their_limit() -> None:
    many = {f"c{number}": {"AXRole": "AXButton", "AXTitle": f"Color {number}"} for number in range(500)}
    nodes = page("m", m=menu(*many), **many)

    assert len(menucontrols.listed(FakeReader(nodes).ax, ["m"], 1)) == menucontrols.MOST_CONTROLS
