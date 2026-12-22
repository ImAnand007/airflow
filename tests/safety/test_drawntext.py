from __future__ import annotations

import pytest

from runtime import axtree, safety
from runtime.actions import Action, parse_line
from runtime.executor import DONE
from runtime.snapshot import Element, Snapshot
from tests.safety.test_drawing import DrawingExecutor, DrawingReader
from tests.support.live_board import BOARD


class DocumentReader(DrawingReader):
    focus = "keys"
    has_selected_words = False

    def attrs(self, handle: object, names: list[str]) -> dict[str, str]:
        return {"AXRole": "AXTextArea", "AXTitle": "Document content"} if handle == "keys" else {}

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        comments = [dict(role="AXButton", title="Add comment", _ax="comment")] if self.has_selected_words else []
        open_tab = dict(role="AXRow", title="Tab 1", selected=True, _ax="tab")
        keys = dict(role="AXTextArea", title="Document content", focused=True, _ax="keys")
        nodes = [dict(node, in_web=True, frame=[10, 10, 90, 20]) for node in (*comments, open_tab, keys)]
        page = dict(role="AXWebArea", _ax=BOARD.page, url=BOARD.url, children=nodes)

        return {"tree": dict(role="AXWindow", _ax=BOARD.window, children=[page])}, {}


def test_words_are_erased_although_selecting_them_numbered_the_controls_of_the_page_again() -> None:
    reader = DocumentReader()
    executor = DrawingExecutor(reader)
    screen = axtree.capture(reader, menus=False)
    reader.has_selected_words = True

    outcome = executor.run(parse_line("key delete"), screen, "en")

    assert (outcome.status, outcome.risk, executor.keys) == (DONE, None, ["delete"]), outcome.detail


@pytest.mark.parametrize(("in_web", "is_row_focused", "kind"), [
    (True, False, None), (True, True, "delete"), (False, False, "delete")])
def test_a_row_selected_elsewhere_in_a_page_is_not_what_erasing_its_text_deletes(
        in_web: bool, is_row_focused: bool, kind: str | None) -> None:
    row = Element(1, "AXRow", "row", "Tab 1", selected=True, focused=is_row_focused, in_web=in_web, handle="tab")
    text = Element(2, "AXTextArea", "textarea", "Document content", focused=True, in_web=in_web, handle="keys")
    screen = Snapshot(app={"name": "Browser", "pid": 7}, elements=[row, text])

    risks = [safety.classify(Action("key", text=keys), screen) for keys in ("delete", "cmd+delete")]

    assert [risk.kind if risk else None for risk in risks] == [kind, "delete"]
