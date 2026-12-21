from __future__ import annotations

from runtime.result import DONE, FAILED
from runtime.savepanel import panel_failure
from tests.support.savefakes import DOCUMENT, FOLDER, Files, Scene, saved


def test_the_folder_is_typed_while_the_sheet_the_panel_opened_is_in_front():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.typed == [FOLDER, "nota.txt"]
    assert scene.nodes["path"]["AXValue"] == FOLDER
    assert scene.nodes["path"]["AXParent"] == "folder"
    assert scene.nodes["folder"]["AXParent"] == "panel"


def test_a_failure_with_the_folder_sheet_still_open_closes_it_and_then_the_panel():
    scene = Scene(folder_stuck=True)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "focus_lost", True)
    assert "close folder" in scene.element_pressed
    assert scene.folder_open is False and scene.panel_open is False
