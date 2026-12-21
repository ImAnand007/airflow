from __future__ import annotations

import os

import tests.support.axfakes as F
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import Executor
from runtime.result import DONE, FAILED, STOPPED
from runtime.safety import AllowAll
from runtime.savepanel import (DIALOG_OPEN, FILE_EXISTS, NO_DOCUMENT, NO_FOLDER, NO_NAME_FIELD, NO_PANEL, NOT_WRITTEN,
                               OUTSIDE_HOME, PANEL_STUCK, SavePanel)

HOME = os.path.expanduser("~")
FOLDER = os.path.join(HOME, "Documents")
DOCUMENT = os.path.join(FOLDER, "nota.txt")
APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41}
OPENED = 1000.0
WRITTEN = 2000.0


class Clock:
    """A clock that moves only when a step sleeps, so no wait is ever real."""

    def __init__(self) -> None:
        self.time = OPENED

    def now(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        self.time += seconds


class Files:
    """A file store that answers from sets, so nothing is read or written."""

    def __init__(self, folders=(), files=(), written=None) -> None:
        self.folders = set(folders)
        self.files = set(files)
        self.written = dict(written or {})

    def is_folder(self, path: str) -> bool:
        return path in self.folders

    def exists(self, path: str) -> bool:
        return path in self.files

    def written_since(self, path: str, started: float) -> bool:
        return self.written.get(path, 0.0) >= started


class RaceFiles(Files):
    """A store whose file is absent at the check and there when the panel is answered."""

    def __init__(self, path: str, **built) -> None:
        super().__init__(**built)
        self.path = path
        self.asked = 0

    def exists(self, path: str) -> bool:
        self.asked += 1

        return self.asked > 1 and path == self.path


class Reader(F.FakeReader):
    def front(self) -> dict:
        return dict(APP)

    def actual_front(self) -> dict:
        return dict(APP)


class Scene:
    """A document window whose save panel opens on cmd+s and whose folder sheet answers Enter."""

    def __init__(self, panel=True, closes=True, name_field=True) -> None:
        self.panel_appears = panel
        self.panel_closes = closes
        self.nodes = {
            "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
            "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "nota",
                       "AXFrame": [0, 0, 800, 600], "AXChildren": ["editor"]},
            "editor": {"AXRole": "AXTextArea", "AXTitle": "nota", "AXValue": "hola",
                       "AXFrame": [0, 50, 800, 550]},
            "panel": {"AXRole": "AXSheet", "AXFrame": [200, 100, 400, 300],
                      "AXChildren": ["name", "where", "save"] if name_field else ["where", "save"]},
            "name": {"AXRole": "AXTextField", "AXTitle": "Save As", "AXValue": "nota", "AXFocused": True,
                     "AXFrame": [220, 120, 200, 22]},
            "where": {"AXRole": "AXPopUpButton", "AXTitle": "Where", "AXFrame": [220, 150, 200, 22]},
            "save": {"AXRole": "AXButton", "AXTitle": "Save", "AXFrame": [540, 360, 60, 22]},
            "folder": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120], "AXChildren": ["path", "go"]},
            "path": {"AXRole": "AXTextField", "AXTitle": "Go to folder", "AXFocused": True,
                     "AXFrame": [320, 170, 300, 22]},
            "go": {"AXRole": "AXButton", "AXTitle": "Go", "AXFrame": [540, 240, 60, 22]},
        }
        self.ax = F.CountingAX(self.nodes)
        self.clock = Clock()
        self.pressed: list[str] = []
        self.typed: list[str] = []

    def press(self, combo: str) -> bool:
        self.pressed.append(combo)
        if combo == "cmd+s":
            self._open("panel", "name")
        elif combo == "cmd+shift+g":
            self._open("folder", "path")
        elif combo == "enter":
            self._enter()

        return True

    def type_text(self, text: str) -> bool:
        self.typed.append(text)

        return True

    def panel(self, files: Files, stop=lambda: False) -> SavePanel:
        return SavePanel(Reader(self.ax), self.press, self.type_text, stop,
                         files=files, sleep=self.clock.sleep, now=self.clock.now)

    def _open(self, sheet: str, field: str) -> None:
        if sheet == "panel" and not self.panel_appears:
            return
        if sheet in self.nodes["window"]["AXChildren"]:
            return
        self.nodes["window"]["AXChildren"].append(sheet)
        self._focus(field)

    def _enter(self) -> None:
        children = self.nodes["window"]["AXChildren"]
        if "folder" in children:
            children.remove("folder")
            self._focus("name")
            return
        if "panel" in children and self.panel_closes:
            children.remove("panel")

    def _focus(self, field: str) -> None:
        for node in self.nodes.values():
            if isinstance(node, dict):
                node["AXFocused"] = False
        self.nodes[field]["AXFocused"] = True


def document_window() -> Snapshot:
    return Snapshot(app=dict(APP), window="nota",
                    elements=[Element(1, "AXTextArea", "textarea", "nota", value="hola")])


def saved(scene: Scene, files: Files, path: str = "~/Documents/nota.txt", stop=lambda: False):
    return scene.panel(files, stop).save(parse_line(f'save "{path}"'), document_window())


def test_a_document_is_saved_through_the_panel_to_the_given_path():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: WRITTEN})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.typed == [FOLDER, "nota.txt"]
    assert scene.pressed == ["cmd+s", "cmd+shift+g", "enter", "cmd+a", "enter"]


def test_the_name_field_is_emptied_before_the_file_name_is_typed():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: WRITTEN})

    saved(scene, files)

    assert scene.pressed[:3] == ["cmd+s", "cmd+shift+g", "enter"]
    assert "cmd+a" in scene.pressed


def test_a_panel_that_never_appears_fails_with_what_blocked():
    scene = Scene(panel=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == NO_PANEL
    assert scene.typed == []


def test_a_panel_without_a_name_field_fails_with_what_blocked():
    scene = Scene(name_field=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == NO_NAME_FIELD
    assert scene.typed == []


def test_an_existing_file_is_never_overwritten():
    scene = Scene()
    files = Files(folders={FOLDER}, files={DOCUMENT})

    result = saved(scene, files)

    assert result.status == FAILED and result.detail == FILE_EXISTS
    assert scene.pressed == [] and scene.typed == []


def test_a_path_outside_the_home_folder_is_refused_with_the_path_policy_wording():
    scene = Scene()

    result = saved(scene, Files(), path="/etc/nota.txt")

    assert result.status == FAILED and result.detail == OUTSIDE_HOME
    assert scene.pressed == []


def test_a_folder_that_is_not_there_fails_with_what_blocked():
    scene = Scene()

    result = saved(scene, Files())

    assert result.status == FAILED and result.detail == NO_FOLDER
    assert scene.pressed == []


def test_a_file_that_was_not_written_fails_with_what_blocked():
    scene = Scene()

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == NOT_WRITTEN
    assert "nota.txt" in scene.typed


def test_a_panel_that_does_not_close_fails_with_what_blocked():
    scene = Scene(closes=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == PANEL_STUCK
    assert scene.pressed[-1] == "enter"


def test_a_replace_prompt_is_answered_by_failing():
    scene = Scene(closes=False)
    files = RaceFiles(DOCUMENT, folders={FOLDER}, written={DOCUMENT: WRITTEN})

    result = saved(scene, files)

    assert result.status == FAILED and result.detail == FILE_EXISTS
    assert scene.pressed[-1] == "enter"


def test_no_document_in_front_fails_before_the_panel_is_asked_for():
    scene = Scene()

    result = scene.panel(Files(folders={FOLDER})).save(parse_line('save "~/Documents/nota.txt"'),
                                                      Snapshot(app=dict(APP)))

    assert result.status == FAILED and result.detail == NO_DOCUMENT
    assert scene.pressed == []


def test_a_dialog_already_open_fails_before_the_shortcut_is_sent():
    scene = Scene()

    result = scene.panel(Files(folders={FOLDER})).save(parse_line('save "~/Documents/nota.txt"'),
                                                      Snapshot(app=dict(APP), dialog="sheet", elements=[Element(1, "AXButton", "button", "Save")]))

    assert result.status == FAILED and result.detail == DIALOG_OPEN
    assert scene.pressed == []


def test_a_stopped_action_reports_stopped():
    scene = Scene(panel=False)

    result = saved(scene, Files(folders={FOLDER}), stop=lambda: True)

    assert result.status == STOPPED


def test_the_executor_dispatches_a_save_line_to_the_panel():
    reader = Reader(F.CountingAX(Scene().nodes))

    result = Executor(reader, AllowAll()).run(parse_line('save "/etc/nota.txt"'), document_window(), "en")

    assert result.status == FAILED and result.detail == OUTSIDE_HOME
