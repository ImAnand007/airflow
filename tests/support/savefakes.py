from __future__ import annotations

import os
from collections.abc import Callable

import tests.support.axfakes as F
from runtime.actions import parse_line
from runtime.result import Result
from runtime.savepanel import SavePanel

HOME = os.path.expanduser("~")
FOLDER = os.path.join(HOME, "Documents")
DOCUMENT = os.path.join(FOLDER, "nota.txt")
ORIGINAL = os.path.join(HOME, "viejo.txt")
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


class MenuAX(F.CountingAX):
    """A counting backend that also answers the one accessibility action the save flow uses."""

    def __init__(self, nodes: dict, on_press: Callable[[object, str], None] | None = None) -> None:
        super().__init__(nodes)
        self.AS = self
        self.last_error = 0
        self.on_press = on_press

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        if self.on_press is not None:
            self.on_press(handle, action)

        return 0


class Reader(F.FakeReader):
    def front(self) -> dict:
        return dict(APP)


class Scene:
    """A document window whose save panel is a sheet the app puts in front of it."""

    def __init__(self, panel=True, closes=True, name_field=True, document=None, extension=None,
                 reject_folder=False, steal_after=None, steal_to="password", stop_after=None,
                 open_panel=False, replace=False, save_as="option", window=True) -> None:
        self.panel_appears = panel
        self.panel_closes = closes
        self.name_field = name_field
        self.document = document
        self.extension = extension
        self.reject_folder = reject_folder
        self.steal_after = steal_after
        self.steal_to = steal_to
        self.stop_after = stop_after
        self.replace = replace
        self.save_as = save_as
        self.stopped = False
        self.panel_open = False
        self.folder_open = False
        self.replace_open = False
        self.in_place: list[str] = []
        self.pressed: list[str] = []
        self.element_pressed: list[str] = []
        self.typed: list[str] = []
        self.duplicated = 0
        self.nodes = self._nodes()
        if not window:
            self.nodes["app"]["AXFocusedWindow"] = None
        self.ax = MenuAX(self.nodes, on_press=self._element_press)
        self.clock = Clock()
        if open_panel:
            self._open_panel()

    def _nodes(self) -> dict:
        document = self.document or ""
        file_items = ["save item"]
        if self.save_as == "option":
            file_items += ["duplicate item", "save as item"]
        elif self.save_as == "plain":
            file_items.append("save as item")
        return {
            "app": {"AXFocusedWindow": "window", "AXMenuBar": "menu bar"},
            "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "nota",
                       "AXFrame": [0, 0, 800, 600], "AXChildren": ["editor"], "AXDocument": document},
            "editor": {"AXRole": "AXTextArea", "AXTitle": "nota", "AXValue": "hola",
                       "AXFrame": [0, 50, 800, 550]},
            "panel": {"AXRole": "AXSheet", "AXIdentifier": "save-panel", "AXFrame": [200, 100, 400, 300],
                      "AXChildren": ["split"]},
            "split": {"AXRole": "AXSplitGroup", "AXFrame": [200, 100, 400, 300],
                      "AXChildren": ["name", "where", "save", "cancel"] if self.name_field
                      else ["where", "save", "cancel"]},
            "name": {"AXRole": "AXTextField", "AXIdentifier": "saveAsNameTextField", "AXTitle": "Save As",
                     "AXValue": "", "AXFocused": False, "AXFrame": [220, 120, 200, 22]},
            "where": {"AXRole": "AXPopUpButton", "AXTitle": "Where", "AXValue": HOME,
                      "AXFrame": [220, 150, 200, 22]},
            "save": {"AXRole": "AXButton", "AXSubrole": "AXDefaultButton", "AXTitle": "Save",
                     "AXFrame": [540, 360, 60, 22]},
            "cancel": {"AXRole": "AXButton", "AXSubrole": "AXCancelButton", "AXTitle": "Cancel",
                       "AXFrame": [460, 360, 70, 22]},
            "folder": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120], "AXChildren": ["path"]},
            "path": {"AXRole": "AXTextField", "AXTitle": "Go to folder", "AXFocused": False,
                     "AXFrame": [320, 170, 300, 22]},
            "replace": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120],
                        "AXChildren": ["replace cancel", "replace button"]},
            "replace cancel": {"AXRole": "AXButton", "AXSubrole": "AXCancelButton", "AXTitle": "Cancel",
                               "AXFrame": [320, 240, 60, 22]},
            "replace button": {"AXRole": "AXButton", "AXSubrole": "AXDefaultButton", "AXTitle": "Replace",
                               "AXFrame": [400, 240, 80, 22]},
            "password": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password",
                         "AXFocused": False, "AXFrame": [320, 300, 200, 22]},
            "menu bar": {"AXRole": "AXMenuBar", "AXChildren": ["file menu"]},
            "file menu": {"AXRole": "AXMenuBarItem", "AXTitle": "File", "AXChildren": ["file items"]},
            "file items": {"AXRole": "AXMenu", "AXChildren": file_items},
            "save item": {"AXRole": "AXMenuItem", "AXTitle": "Save", "AXEnabled": True,
                          "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 0},
            "duplicate item": {"AXRole": "AXMenuItem", "AXTitle": "Duplicate", "AXEnabled": True,
                               "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 1},
            "save as item": {"AXRole": "AXMenuItem", "AXTitle": "Save As", "AXEnabled": True,
                             "AXMenuItemCmdChar": "S",
                             "AXMenuItemCmdModifiers": 3 if self.save_as == "option" else 1},
        }

    def stop(self) -> bool:
        return self.stopped

    def press(self, combo: str) -> bool:
        self.pressed.append(combo)
        if combo == "cmd+shift+s":
            self.duplicated += 1
        elif combo == "cmd+s":
            self._save_in_place()
        elif combo == "cmd+shift+g":
            self._open_folder()
        elif combo == "enter":
            self._enter()

        return True

    def type_text(self, text: str) -> bool:
        self.typed.append(text)
        focused = self._focused_node()
        if focused is not None:
            value = text + self.extension if focused == "name" and self.extension else text
            self.nodes[focused]["AXValue"] = value

        return True

    def panel(self, files: Files, language: str = "en", stop=None) -> SavePanel:
        return SavePanel(Reader(self.ax), self.press, self.type_text, stop or self.stop,
                         language=language, files=files, sleep=self.clock.sleep, now=self.clock.now)

    def _element_press(self, handle: object, action: str) -> None:
        if action != "AXPress":
            return
        self.element_pressed.append(str(handle))
        if handle == "save as item":
            self._open_panel()
        elif handle == "cancel":
            self._cancel()

    def _save_in_place(self) -> None:
        if self.document:
            self.in_place.append(self.document)
            return
        self._open_panel()

    def _open_panel(self) -> None:
        if not self.panel_appears or self.panel_open:
            return
        self.panel_open = True
        self.nodes["window"]["AXChildren"].append("panel")
        self._show("panel")
        self._focus("name" if self.name_field else "save")
        if self.stop_after == "panel":
            self.stopped = True

    def _close_panel(self) -> None:
        self.panel_open = False
        self._drop("panel")
        self._show("window")

    def _open_folder(self) -> None:
        if not self.panel_open or self.folder_open:
            return
        self.folder_open = True
        self.nodes["panel"]["AXChildren"].append("folder")
        self._show("folder")
        self._focus("path")

    def _enter(self) -> None:
        if self.folder_open:
            self._close_folder()
            return
        if self.replace_open:
            self._close_replace()
            return
        if self.panel_open and self.replace:
            self._show_replace()
            return
        if self.panel_open and self.panel_closes:
            self._close_panel()

    def _close_folder(self) -> None:
        self.folder_open = False
        if "folder" in self.nodes["panel"]["AXChildren"]:
            self.nodes["panel"]["AXChildren"].remove("folder")
        if not self.reject_folder:
            self.nodes["where"]["AXValue"] = self.nodes["path"]["AXValue"]
        self._show("panel")
        self._settle_after_folder()

    def _settle_after_folder(self) -> None:
        if self.steal_after != "folder":
            self._focus("name")
            return
        if self.steal_to not in self.nodes["split"]["AXChildren"]:
            self.nodes["split"]["AXChildren"].append(self.steal_to)
        self._focus(self.steal_to)

    def _show_replace(self) -> None:
        self.panel_open = False
        self._drop("panel")
        self.replace_open = True
        self.nodes["window"]["AXChildren"].append("replace")
        self._show("replace")
        self._focus("replace button")

    def _close_replace(self) -> None:
        self.replace_open = False
        self._drop("replace")
        self._show("window")

    def _cancel(self) -> None:
        self.panel_open = False
        self.folder_open = False
        self.replace_open = False
        for node in ("panel", "folder", "replace"):
            self._drop(node)
        self._show("window")

    def _drop(self, node: str) -> None:
        if node in self.nodes["window"]["AXChildren"]:
            self.nodes["window"]["AXChildren"].remove(node)

    def _show(self, node: str) -> None:
        self.nodes["app"]["AXFocusedWindow"] = node

    def _focused_node(self) -> str | None:
        for name, node in self.nodes.items():
            if node.get("AXFocused"):
                return name

        return None

    def _focus(self, field: str) -> None:
        for node in self.nodes.values():
            node["AXFocused"] = False
        if field in self.nodes:
            self.nodes[field]["AXFocused"] = True


def saved(scene: Scene, files: Files, path: str = "~/Documents/nota.txt", language: str = "en") -> Result:
    return scene.panel(files, language).save(parse_line(f'save "{path}"'))
