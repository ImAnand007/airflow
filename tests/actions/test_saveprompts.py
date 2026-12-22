from __future__ import annotations

import os

import pytest

from runtime.result import DONE, FAILED
from tests.support.savefakes import FOLDER, Files, Scene, saved

PAGE = os.path.join(FOLDER, "fish.html")
STANDARD = 'You have used the extension ".html" at the end of the name. The standard extension is ".txt".'
REQUIRED = 'You cannot save this document with the extension ".html". The required extension is ".rtf".'


class AskingScene(Scene):
    """An editor whose save panel asks about the extension, in a sheet over the panel, before it writes."""

    def __init__(self, question: str, choices: tuple[str, ...], replace: bool = False) -> None:
        super().__init__()
        self.asks_to_replace = replace
        self.asking = False
        self.nodes["question"] = {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120], "AXParent": "panel",
                                  "AXChildren": ["question text", *choices, "question cancel"]}
        self.nodes["question text"] = {"AXRole": "AXStaticText", "AXValue": question, "AXFrame": [320, 170, 340, 22]}
        self.nodes["question cancel"] = {**self.nodes["replace cancel"], "AXParent": "question"}
        for place, choice in enumerate(choices):
            self.nodes[choice] = {"AXRole": "AXButton", "AXTitle": choice, "AXParent": "question",
                                  "AXFrame": [320 + 90 * place, 240, 80, 22]}

    def _enter(self) -> None:
        if self.folder_open or self.replace_open or not self.panel_open:
            super()._enter()
            return
        self.asking = True
        self.nodes["panel"]["AXChildren"].append("question")
        self._show("question")

    def _element_press(self, handle: object, action: str) -> None:
        super()._element_press(handle, action)
        if not self.asking or not str(handle).startswith(("Use", "Usar", "question")):
            return
        self.asking = False
        self.nodes["panel"]["AXChildren"].remove("question")
        self._show("window")
        if handle == "question cancel":
            return
        if self.asks_to_replace:
            self._show_replace()
            return
        self._close_panel()


@pytest.mark.parametrize("choices", [
    ("Use both", "Use .txt", "Use .html"),
    ("Usar .html", "Usar .txt"),
])
def test_the_extension_asked_for_is_kept_when_the_panel_asks_about_it(choices: tuple[str, ...]) -> None:
    scene = AskingScene(STANDARD, choices)

    result = saved(scene, Files(folders={FOLDER}, written={PAGE: 2000.0}), path="~/Documents/fish.html")

    assert result.status == DONE and result.detail == PAGE
    assert scene.element_pressed[-1].endswith(".html")


def test_a_file_that_exists_is_still_replaced_after_the_question_about_its_extension() -> None:
    scene = AskingScene(STANDARD, ("Use .html", "Use .txt"), replace=True)

    result = saved(scene, Files(folders={FOLDER}, files={PAGE}, written={PAGE: 2000.0}), path="~/Documents/fish.html")

    assert result.status == DONE and result.detail == f"replaced {PAGE}"


@pytest.mark.parametrize("choices", [
    ("Use both", "Use .rtf"),
    ("Change .html to .rtf",),
    ("Use .html", "Use .html once"),
])
def test_a_question_that_does_not_offer_that_extension_alone_is_closed_and_told(choices: tuple[str, ...]) -> None:
    scene = AskingScene(REQUIRED, choices)

    result = saved(scene, Files(folders={FOLDER}), path="~/Documents/fish.html")

    assert result.status == FAILED and "You cannot save this document" in result.detail
    assert choices[-1] in result.detail and result.detail.endswith("(the panel was closed)")
    assert not set(choices) & set(scene.element_pressed)
    assert not scene.asking and not scene.panel_open
