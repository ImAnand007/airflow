from __future__ import annotations

from runtime.request import user_message
from runtime.snapshot import Element, Snapshot


def test_a_planner_is_shown_the_menu_bar_a_page_draws_and_not_the_history_of_the_browser() -> None:
    header = Element(1, "AXMenuItem", "menu", "Datos", handle="data", in_web=True)
    canvas = Element(2, "AXImage", "canvas", "surface", handle="c", in_web=True)
    history = Element(3, "AXMenuItem", "menu", "Historial > Una página", handle="h")
    screen = Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}, window="Hoja",
                      elements=[header, canvas, history])

    told = user_message("es", "ordená la tabla por precio", screen, [], values=True)

    assert '#1 menu "Datos"' in told and "Historial" not in told
