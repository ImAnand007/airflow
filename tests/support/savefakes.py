from __future__ import annotations

import os
from collections.abc import Callable

import tests.support.axfakes as F
from runtime import axtree
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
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


class RaceFiles(Files):
    """A store whose file is absent at the check and there when the panel is answered."""

    def __init__(self, path: str, **built) -> None:
        super().__init__(**built)
        self.path = path
        self.asked = 0

    def exists(self, path: str) -> bool:
        self.asked += 1

        return self.asked > 1 and path == self.path


class MenuAX(F.CountingAX):
    """A counting backend that also answers the one accessibility action the save flow uses."""

    def __init__(self, nodes: dict, on_press: Callable[[object, str], None] | None = None) -> None:
        super().__init__(nodes)
        self.AS = self
        self.on_press = on_press

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        if self.on_press is not None:
            self.on_press(handle, action)

        return 0


class Reader(F.FakeReader):
    def front(self) -> dict:
        return dict(APP)

    def actual_front(self) -> dict:
        return dict(APP)


class Scene:
    """A document window whose save-as panel opens on cmd+shift+s and whose folder sheet answers Enter."""

    def __init__(self, panel=True, closes=True, name_field=True, original=None, rewrite_name=None,
                 reject_folder=False, steal_after=None, steal_to="password", stop_after=None,
                 open_panel=False, replace=False, shortcut_opens=True) -> None:
        self.panel_appears = panel
        self.panel_closes = closes
        self.name_field = name_field
        self.original = original
        self.rewrite_name = rewrite_name
        self.reject_folder = reject_folder
        self.steal_after = steal_after
        self.steal_to = steal_to
        self.stop_after = stop_after
        self.replace = replace
        self.shortcut_opens = shortcut_opens
        self.stopped = False
        self.in_place: list[str] = []
        self.nodes = {
            "app": {"AXFocusedWindow": "window", "AXMenuBar": "menu bar"},
            "window": {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": "nota",
                       "AXFrame": [0, 0, 800, 600], "AXChildren": ["editor"]},
            "editor": {"AXRole": "AXTextArea", "AXTitle": "nota", "AXValue": "hola",
                       "AXFrame": [0, 50, 800, 550]},
            "panel": {"AXRole": "AXSheet", "AXFrame": [200, 100, 400, 300],
                      "AXChildren": ["name", "where", "save"] if name_field else ["where", "save"]},
            "name": {"AXRole": "AXTextField", "AXTitle": "Save As", "AXValue": "", "AXFocused": False,
                     "AXFrame": [220, 120, 200, 22]},
            "where": {"AXRole": "AXPopUpButton", "AXTitle": "Where", "AXValue": HOME,
                      "AXFrame": [220, 150, 200, 22]},
            "save": {"AXRole": "AXButton", "AXTitle": "Save", "AXFrame": [540, 360, 60, 22]},
            "folder": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120], "AXChildren": ["path", "go"]},
            "path": {"AXRole": "AXTextField", "AXTitle": "Go to folder", "AXFocused": False,
                     "AXFrame": [320, 170, 300, 22]},
            "go": {"AXRole": "AXButton", "AXTitle": "Go", "AXFrame": [540, 240, 60, 22]},
            "replace": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120],
                        "AXChildren": ["cancel", "replace button"]},
            "cancel": {"AXRole": "AXButton", "AXTitle": "Cancel", "AXFrame": [320, 240, 60, 22]},
            "replace button": {"AXRole": "AXButton", "AXTitle": "Replace", "AXFrame": [400, 240, 80, 22]},
            "password": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password",
                         "AXFocused": False, "AXFrame": [320, 300, 200, 22]},
            "menu bar": {"AXRole": "AXMenuBar", "AXChildren": ["app menu", "file menu"]},
            "app menu": {"AXRole": "AXMenuBarItem", "AXTitle": "Notes", "AXChildren": ["app items"]},
            "app items": {"AXRole": "AXMenu", "AXChildren": ["about"]},
            "about": {"AXRole": "AXMenuItem", "AXTitle": "About Notes", "AXEnabled": True},
            "file menu": {"AXRole": "AXMenuBarItem", "AXTitle": "File", "AXChildren": ["file items"]},
            "file items": {"AXRole": "AXMenu", "AXChildren": ["save item", "save as item"]},
            "save item": {"AXRole": "AXMenuItem", "AXTitle": "Save", "AXEnabled": True,
                          "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 0},
            "save as item": {"AXRole": "AXMenuItem", "AXTitle": "Save As...", "AXEnabled": True,
                             "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 1},
        }
        self.ax = MenuAX(self.nodes, on_press=self._menu_press)
        self.clock = Clock()
        self.pressed: list[str] = []
        self.typed: list[str] = []
        if open_panel:
            self._open_panel("open")

    def stop(self) -> bool:
        return self.stopped

    def press(self, combo: str) -> bool:
        self.pressed.append(combo)
        if combo == "cmd+shift+s":
            self._open_panel("shortcut")
        elif combo == "cmd+s":
            self._save_in_place()
        elif combo == "cmd+shift+g":
            self._open("folder", "path")
        elif combo == "enter":
            self._enter()

        return True

    def type_text(self, text: str) -> bool:
        self.typed.append(text)
        focused = self._focused_node()
        if focused is not None:
            node = self.nodes[focused]
            if focused == "name" and self.rewrite_name is not None:
                node["AXValue"] = self.rewrite_name
            else:
                node["AXValue"] = text

        return True

    def panel(self, files: Files, language: str = "en", stop=None) -> SavePanel:
        return SavePanel(Reader(self.ax), self.press, self.type_text, stop or self.stop,
                         language=language, files=files, sleep=self.clock.sleep, now=self.clock.now)

    def _menu_press(self, handle: object, action: str) -> None:
        if action == "AXPress" and handle in ("save item", "save as item"):
            self._open_panel("menu")

    def _save_in_place(self) -> None:
        if self.original is None:
            self._open_panel("shortcut")
            return
        self.in_place.append(self.original)

    def _open_panel(self, via: str) -> None:
        if not self.panel_appears or "panel" in self.nodes["window"]["AXChildren"]:
            return
        if via == "shortcut" and not self.shortcut_opens:
            return
        self.nodes["window"]["AXChildren"].append("panel")
        self.nodes["where"]["AXValue"] = HOME if self.original is None else os.path.dirname(self.original)
        self._focus("name" if self.name_field else "save")
        if self.stop_after == "panel":
            self.stopped = True

    def _open(self, sheet: str, field: str) -> None:
        if "panel" not in self.nodes["window"]["AXChildren"] or sheet in self.nodes["window"]["AXChildren"]:
            return
        self.nodes["window"]["AXChildren"].append(sheet)
        self._focus(field)

    def _enter(self) -> None:
        children = self.nodes["window"]["AXChildren"]
        if "folder" in children:
            children.remove("folder")
            if not self.reject_folder:
                self.nodes["where"]["AXValue"] = self.nodes["path"]["AXValue"]
            self._settle_after_folder()
            return
        if "replace" in children:
            children.remove("replace")
            return
        if "panel" in children and self.panel_closes:
            if self.replace:
                children.remove("panel")
                children.append("replace")
                self._focus("replace button")
                return
            children.remove("panel")

    def _settle_after_folder(self) -> None:
        if self.steal_after != "folder":
            self._focus("name")
            return
        if self.steal_to not in self.nodes["panel"]["AXChildren"]:
            self.nodes["panel"]["AXChildren"].append(self.steal_to)
        self._focus(self.steal_to)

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


def document_window() -> Snapshot:
    return Snapshot(app=dict(APP), window="nota",
                    elements=[Element(1, "AXTextArea", "textarea", "nota", value="hola")])


def panel_window() -> Snapshot:
    """The document window with the save panel already open and its name field focused."""
    return Snapshot(app=dict(APP), window="nota", dialog="sheet",
                    elements=[Element(1, "AXTextField", "textfield", "Save As", focused=True, handle="name")])


def window_with_menus(scene: Scene) -> Snapshot:
    """The document window and the app's menu bar, as the executor reads them before a save."""
    return axtree.capture(Reader(scene.ax))


def saved(scene: Scene, files: Files, path: str = "~/Documents/nota.txt", language: str = "en") -> Result:
    return scene.panel(files, language).save(parse_line(f'save "{path}"'), document_window())
