from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from action.mlx_selector import MLXSelector
from runtime.actions import Action
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from runtime.snapshot import Element, Snapshot
from tests.support.drawnpages import KEYS_ONLY, drawn_document, drawn_sheet, page
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession


def tool(number: int, label: str, kind: str = "button") -> Element:
    return Element(number, "AXButton", kind, label, in_web=True)


TOOLS = (tool(21, "Cambiar nombre", "textfield"), tool(22, "Cambiar fondo"), tool(23, "Compartir. Privado, solo para mí."),
         tool(24, "Crear imagen de diapositiva"), tool(25, "Insertar comentario (⌘+Opción+M)"),
         Element(26, "AXMenuItem", "menu", "Edición > Deshacer"), tool(27, "Iniciar presentación (⌘+Intro)"),
         tool(28, "Borrar formato"), tool(29, "Forma"), tool(30, "Cuadro de texto"), tool(31, "Nueva diapositiva (Ctrl+M)"),
         tool(32, "Añadir hoja"), tool(33, "Insertar gráfico"), tool(34, "Crear un filtro", "checkbox"),
         tool(35, "Share. Private to only me."), tool(36, "Negrita (⌘B)", "checkbox"))


def selector(reply: str, *, has_planner: bool = True) -> MLXSelector:
    """The local selector with a model that always gives this reply."""
    chosen = MLXSelector.__new__(MLXSelector)
    chosen.min_confidence, chosen.has_planner = 0.0, has_planner
    call = SimpleNamespace(confidence=1.0, candidates=list(range(1, 60)), errors=[])
    chosen.decide = lambda *rest: (reply, call)

    return chosen


def planned(reply: str, request: str, screen: Snapshot | None = None, code: str = "es") -> list[Action]:
    return list(selector(reply).plan(code, request, screen or drawn_document(*TOOLS), []))


@pytest.mark.parametrize(("request_text", "reply"), [
    ("cambiá el título por Nuestra misión", 'type #21 "Nuestra misión"'), ("cambialo por Fin", 'type #21 "Fin"'),
    ("cambiá el nombre de la hoja por Gastos", 'type #21 "Gastos"'), ("cambiá el documento por Fin", 'type #21 "Fin"'),
    ("poné de título Airflow", 'type #7 "Airflow"'), ("en el título escribí Airflow", 'type "Airflow"'),
    ("cambiá el fondo a azul", "press #22"), ("agregá una imagen", "press #24"), ("borrá esta diapositiva", "press #26"),
    ("guardá la presentación", "press #27"), ("borralo", "press #28"), ("borrá el formato del título", "press #28"),
    ("borrá el cuadro del título", "key delete")])
def test_a_request_that_says_more_than_the_name_of_a_tool_beside_a_drawn_document_is_left_to_the_planner(
        request_text: str, reply: str) -> None:
    assert planned(reply, request_text) == [Action("wait")]


@pytest.mark.parametrize(("request_text", "reply"), [
    ("borrá la forma", "press #29"), ("eliminá la forma", "press #29"), ("mové la forma a la derecha", "press #29"),
    ("seleccioná la forma", "press #29"), ("borrá el cuadro de texto", "press #30"), ("borrá el comentario", "press #25"),
    ("borrá el filtro", "press #34"), ("sacá el gráfico", "press #33"), ("podés borrar la forma", "press #29")])
def test_what_is_taken_away_or_moved_is_never_answered_by_the_tool_that_makes_one(request_text: str, reply: str) -> None:
    assert planned(reply, request_text) == [Action("wait")]


@pytest.mark.parametrize("opening", ["hacé clic en", "hacé click en", "haz clic en", "hacer clic en", "dale clic a", "tocá",
                                     "podés apretar", "por favor hacé clic en"])
@pytest.mark.parametrize(("name", "number"), [
    ("compartir", 23), ("el botón compartir", 23), ("cuadro de texto", 30), ("iniciar presentación", 27),
    ("nueva diapositiva", 31), ("la forma", 29), ("deshacer", 1), ("añadir hoja", 32), ("insertar gráfico", 33),
    ("crear un filtro", 34)])
@pytest.mark.parametrize("screen", [drawn_document(*TOOLS), drawn_sheet("B5", *TOOLS), drawn_sheet("1:1", *TOOLS)])
def test_a_press_of_a_control_by_its_name_stays_on_this_mac(opening: str, name: str, number: int, screen: Snapshot) -> None:
    assert [action.target for action in planned(f"press #{number}", f"{opening} {name}", screen)] == [number]


@pytest.mark.parametrize(("code", "request_text", "reply"), [
    ("es", "cambiá el nombre por Nuestra misión", 'type #21 "Nuestra misión"'),
    ("es", "cambiá el nombre de la presentación por Plan", 'type #21 "Plan"'),
    ("es", "escribí hola", 'type #7 "hola"'), ("en", "write hello", 'type "hello"'), ("es", "deshacelo", "key cmd+z"),
    ("es", "cambiá el fondo", "press #22"), ("es", "compartí la presentación", "press #23"), ("es", "compartir", "press #23"),
    ("es", "iniciá la presentación", "press #27"), ("es", "borrá el formato", "press #28"), ("es", "poné negrita", "press #36"),
    ("es", "agregá un comentario", "press #25"), ("es", "abrí las notas", 'open_app "Notes"'),
    ("en", "can you press share", "press #35"), ("en", "click on the share button", "press #35"), ("en", "share it", "press #35")])
def test_a_request_that_names_a_tool_beside_a_drawn_document_is_carried_out_here(code: str, request_text: str,
                                                                                  reply: str) -> None:
    assert [action.verb for action in planned(reply, request_text, code=code)] == [reply.split()[0]]


@pytest.mark.parametrize(("label", "request_text", "answer"), [
    ("Message", "open the trip to Lima chat", "Trip to Lima, yesterday"), ("Ask anything", "upload a file", "Attach"),
    ("Add a comment", "assign it to me", "Assignees"), ("Source text", "open the saved translations", "Saved"),
    ("Add a comment", "go to the pull requests tab", "Pull requests 12"), ("Message", "close it", "Dismiss")])
def test_a_page_with_an_empty_box_to_write_in_is_still_worked_on_by_meaning(label: str, request_text: str, answer: str) -> None:
    box = replace(KEYS_ONLY, label=label, value="")
    focused, idle = page(tool(20, answer), box), page(tool(20, answer), replace(box, focused=False))

    assert [action.target for screen in (focused, idle) for action in planned("press #20", request_text, screen, "en")] == [20, 20]


def test_the_nearest_name_is_still_taken_when_nobody_else_can_be_asked() -> None:
    alone = selector('type #21 "Fin"', has_planner=False)

    assert [action.target for action in alone.plan("es", "cambiá el título por Fin", drawn_document(*TOOLS), [])] == [21]


@pytest.mark.parametrize("has_planner", [True, False])
def test_the_selector_is_told_whether_a_planner_is_behind_it(request: pytest.FixtureRequest, has_planner: bool) -> None:
    session = FakeSession([{"line": "press #2", "status": "done"}])
    session.brain = selector("press #2", has_planner=not has_planner)
    live = LiveCommand(session, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                       cloud=FakeSession([]) if has_planner else None)
    request.addfinalizer(live.close)

    live._brain_clause(Step(0, "other", BRAIN, None, "cambiá el fondo"), "es")

    assert session.brain.has_planner is has_planner
