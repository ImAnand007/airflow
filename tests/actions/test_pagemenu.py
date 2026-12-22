from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree
from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll
from runtime.snapshot import Element
from tests.support.menufakes import FakeReader, Hands, item, snap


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
