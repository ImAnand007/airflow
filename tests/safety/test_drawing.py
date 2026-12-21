from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import axtree, pointrules, pointwords
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.safety import DenyAll
from runtime.snapshot import Element, Snapshot
from tests.routing.test_routing import Commands
from tests.support.live_board import BOARD, BOARD_APP, BoardAccessibility


class DrawingReader(BoardAccessibility):
    focus = BOARD.page
    hit = "paper"

    @property
    def ax(self) -> DrawingReader:
        return self

    def front(self) -> dict:
        return BOARD_APP.copy()

    actual_front = front

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedUIElement":
            return self.focus
        if name == "AXParent":
            return BOARD.page if handle == "paper" else None
        return super().attr_raw(handle, name)

    def element_at(self, pid: int, x: float, y: float) -> object:
        return self.hit

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        paper = dict(role="AXImage", in_web=True, frame=[0, 0, 800, 800], _ax="paper")
        tools = [dict(role="AXButton", title=name, in_web=True, _ax=name, frame=[10, 10, 20, 20])
                 for name in ("Rectangle", "Ellipse", "Arrow")]
        page = dict(role="AXWebArea", _ax=BOARD.page, url=BOARD.url, children=[paper, *tools])
        return {"tree": dict(role="AXWindow", _ax=BOARD.window, children=[page])}, {}


class DrawingExecutor(Executor):
    def __init__(self, reader: DrawingReader) -> None:
        super().__init__(reader, "direct")
        self.keys: list[str] = []
        self.change_focus = False

    def _press(self, combo: str) -> bool:
        self.keys.append(combo)
        if self.change_focus:
            self.reader.focus = "sidebar"
        return True


class DrawingCommands(Commands):
    def __init__(self) -> None:
        super().__init__()
        self.ex = DrawingExecutor(DrawingReader())
        self.session.reader = self.ex.reader

    def _read_fresh(self) -> Snapshot:
        return axtree.capture(self.ex.reader, menus=False)


@pytest.mark.parametrize(("text", "code", "keys"), [
    ("limpiá el canvas", "es", ["cmd+a", "delete"]),
    ("borrá el elemento seleccionado", "es", ["delete"]),
    ("clear the canvas", "en", ["cmd+a", "delete"]),
    ("delete the selected shape", "en", ["delete"]),
])
def test_explicit_drawing_edits_do_not_prompt(text: str, code: str, keys: list[str]) -> None:
    command = DrawingCommands()
    try:
        command.finish(text, code)
        assert command.ex.keys == keys
        assert command.ex.consent.pending() is None
    finally:
        command.close()


def test_changing_focus_after_select_all_cancels_the_erase() -> None:
    command = DrawingCommands()
    command.ex.change_focus = True
    try:
        command.finish("clear the canvas", "en")
        assert command.ex.keys == ["cmd+a"]
    finally:
        command.close()


@pytest.mark.parametrize("focus", [None, "sidebar", "address"])
def test_the_drawing_request_cannot_clear_an_unrelated_control(focus: object) -> None:
    command = DrawingCommands()
    command.ex.reader.focus = focus
    try:
        command.finish("clear the canvas", "en")
        assert not command.ex.keys
    finally:
        command.close()


def test_an_explicit_deny_policy_blocks_deletion() -> None:
    executor = DrawingExecutor(DrawingReader())
    executor.confirmer = DenyAll()
    screen = axtree.capture(executor.reader, menus=False)
    outcome = executor.run(parse_line("key delete"), screen, "en")
    assert outcome.status == "refused" and not executor.keys


@pytest.mark.parametrize("line", ["press #1 310 320", "drag #1 330 350 480 520"])
def test_a_blank_drawing_point_needs_live_surface_evidence(line: str) -> None:
    reader = DrawingReader()
    screen = axtree.capture(reader, menus=False)
    paper = screen.get(1)
    assert paper and paper.kind == "canvas"

    def judge(reading: pointwords.Under) -> pointrules.Judged:
        return pointrules.judge(parse_line(line), screen, paper, reader, read=lambda *_: reading)

    outcome = judge(pointwords.Under())
    assert not outcome.failure and not outcome.risk
    assert judge(pointwords.Under(readable=False)).risk
    reader.hit = "toolbar"
    assert judge(pointwords.Under()).risk
