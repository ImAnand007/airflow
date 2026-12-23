from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.result import DONE, FAILED, STOPPED, Result
from runtime.snapshot import Element, Snapshot
from runtime.world import limits
from runtime.world.perform import Performer
from runtime.world.schema import App, Outcome, World
from runtime.world.submenu import is_within_reach

from .mac import FINDER, Mac, screen

INSERT = ("Celdas l ►", "Filas r ►", "Columnas c ►", "Hoja s Mayús+F11", "Imagen g ►")
ROWS = ("Insertar 1 fila encima r", "Insertar 1 fila debajo b")
OPENS_ROWS, ABOVE = 'press menuitem "Filas r ►"', 'press menuitem "Insertar 1 fila encima r"'


def menu(*names: str, **state) -> Snapshot:
    shown = screen(**state)
    items = [Element(number, "AXMenuItem", "menuitem", name, handle=f'menuitem "{name}"')
             for number, name in enumerate(names, 1)]

    return replace(shown, elements=items, context_menu=True, scope="context menu")


def mac_with(*names: str, opened: tuple[str, ...] = ROWS, opener: str = OPENS_ROWS) -> Mac:
    mac = Mac(menu(*names))
    mac.on(opener, (0.1, menu(*opened)))

    return mac


def press(mac: Mac, name: str, announces: str = "") -> Outcome:
    performer = Performer(mac, mac.look, mac.pump, lambda: mac.now, mac.stopped,
                          opens_a_menu=lambda item: item.label == announces)

    return performer.perform(parse_line(f'press menuitem "{name}"'), World({FINDER: App(FINDER, "Finder")}), "es")


@pytest.mark.parametrize("name", ["Insertar 1 fila encima", "Insertar fila encima", "Fila encima"])
def test_an_item_of_a_menu_that_was_not_open_yet_is_found_by_its_name_and_pressed(name: str) -> None:
    mac = mac_with(*INSERT)

    outcome = press(mac, name)

    assert outcome.result.status == DONE and mac.ran == [OPENS_ROWS, ABOVE]
    assert outcome.result.action == f'press menuitem "{name}"'
    assert mac.now < limits.FIRST_STEP.still + limits.SETTLE_SECONDS


@pytest.mark.parametrize("name", ["Fila", "Fila arriba", "Insertar 2 filas encima"])
def test_a_name_that_fits_no_single_item_presses_none_and_leaves_the_opened_menu_to_the_planner(name: str) -> None:
    mac = mac_with(*INSERT)

    outcome = press(mac, name)

    assert mac.ran == [OPENS_ROWS] and outcome.result.status == FAILED
    assert "choose one of those it lists now" in outcome.result.detail
    assert mac.now < limits.FIRST_STEP.still


@pytest.mark.parametrize("names", [
    ("Insertar 1 fila encima", "Eliminar fila", "Ver más acciones de la fila ►"),
    ("Filas r", "Columnas c ►"),
    ("Filas fijas ►", "Filas agrupadas ►"),
])
def test_no_menu_is_opened_when_it_is_not_clear_which_one_holds_the_item(names: tuple[str, ...]) -> None:
    mac = Mac(menu(*names))

    outcome = press(mac, "Fila arriba")

    assert mac.ran == [] and outcome.result.status == FAILED


def test_an_item_that_only_the_app_says_opens_a_menu_is_opened_too() -> None:
    mac = mac_with("Rows", "Columns", opened=("Insert row above", "Insert row below"), opener='press menuitem "Rows"')

    assert press(mac, "Row above", announces="Rows").result.ok
    assert mac.ran == ['press menuitem "Rows"', 'press menuitem "Insert row above"']


def test_an_item_of_another_menu_that_deletes_still_needs_a_look_first() -> None:
    mac = mac_with("Cortar t ⌘X", "Eliminar d ►", opened=("Eliminar fila f", "Eliminar columna c"),
                   opener='press menuitem "Eliminar d ►"')

    outcome = press(mac, "Eliminar fila")

    assert mac.ran == ['press menuitem "Eliminar d ►"']
    assert outcome.result.risk == "delete"


def test_a_stop_while_the_menu_opens_presses_nothing_more() -> None:
    mac = mac_with(*INSERT)
    mac.stop_at = limits.SEEK_AFTER_SECONDS + 0.1

    assert press(mac, "Fila encima").result.status == STOPPED
    assert ABOVE not in mac.ran


def test_an_item_that_cannot_be_opened_ends_the_line() -> None:
    mac = mac_with(*INSERT)
    mac.answers[OPENS_ROWS] = [Result(FAILED, "", "the element is gone")]

    assert press(mac, "Fila encima").result.status == FAILED and mac.ran == []


@pytest.mark.parametrize(("name", "is_there"), [("Imagen g ►", True), ("Fila encima", True), ("Mover", False)])
def test_a_line_right_after_the_menu_line_goes_on_when_its_item_can_be_reached(name: str, is_there: bool) -> None:
    assert is_within_reach(parse_line(f'press menuitem "{name}"'), menu(*INSERT)) is is_there
