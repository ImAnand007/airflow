from __future__ import annotations

import os
from collections.abc import Callable

import tests.support.axfakes as F
from runtime import axtree
from runtime.actions import parse_line
from runtime.result import Result
from runtime.savepanel import SavePanel
from tests.support.savenodes import Shape, nodes

HOME = os.path.expanduser("~")
FOLDER = os.path.join(HOME, "Documents")
DOCUMENT = os.path.join(FOLDER, "nota.txt")
ORIGINAL = os.path.join(HOME, "viejo.txt")
APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41}
OPENED = 1000.0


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

    def extended(self, path: str) -> list[str]:
        return [found for found in self.written if found.startswith(f"{path}.")]


class MenuAX(F.CountingAX):
    """A counting backend that also answers the one accessibility action the save flow uses."""

    def __init__(self, nodes: dict, on_press: Callable[[object, str], None] | None = None,
                 on_ask: Callable[[object, tuple], None] | None = None) -> None:
        super().__init__(nodes)
        self.AS = self
        self.last_error = 0
        self.on_press = on_press
        self.on_ask = on_ask

    def AXUIElementPerformAction(self, handle: object, action: str) -> int:
        if self.on_press is not None:
            self.on_press(handle, action)

        return 0

    def _ask(self, element: str, names: tuple) -> None:
        if self.on_ask is not None:
            self.on_ask(element, names)
        super()._ask(element, names)


class Reader(F.FakeReader):
    def front(self) -> dict:
        return dict(APP)


class Scene:
    """A document window whose save panel is a sheet the app puts in front of it."""

    def __init__(self, panel=True, closes=True, name_field=True, document=None, extension=None,
                 reject_folder=False, steal_after=None, steal_to="password", stop_after=None,
                 open_panel=False, replace=False, save_as="option", window=True, modal=False,
                 document_missing=False, steal_window=False, stop_on=None, rewrite=None,
                 cancel_button=True, folder_stuck=False) -> None:
        self.panel_appears = panel
        self.panel_closes = closes
        self.name_field = name_field
        self.document = document
        self.extension = extension
        self.rewrite = rewrite
        self.reject_folder = reject_folder
        self.steal_after = steal_after
        self.steal_to = steal_to
        self.stop_after = stop_after
        self.replace = replace
        self.save_as = save_as
        self.modal = modal
        self.steal_window = steal_window
        self.stop_on = stop_on
        self.folder_stuck = folder_stuck
        self.stopped = False
        self.panel_open = False
        self.folder_open = False
        self.replace_open = False
        self.modal_open = False
        self.modal_default = 0
        self.in_place: list[str] = []
        self.pressed: list[str] = []
        self.element_pressed: list[str] = []
        self.typed: list[str] = []
        self.nodes = nodes(Shape(home=HOME, document=document or "", document_missing=document_missing,
                                 save_as=save_as, name_field=name_field, window=window, cancel_button=cancel_button))
        axtree.forget_menus()   # the menus kept for another scene's read share this app and window
        self.ax = MenuAX(self.nodes, on_press=self._element_press, on_ask=self._asked)
        self.clock = Clock()
        if open_panel:
            self._open_panel()

    def stop(self) -> bool:
        return self.stopped

    def press(self, combo: str) -> bool:
        self.pressed.append(combo)
        if combo == "cmd+shift+alt+s":
            self._open_panel()
        elif combo == "cmd+s":
            self._save_in_place()
        elif combo == "cmd+shift+g":
            self._open_folder()
        elif combo == "escape":
            if self.panel_open:
                self._close_panel()
                self._show("window")
        elif combo == "enter":
            self._enter()

        return True

    def type_text(self, text: str) -> bool:
        self.typed.append(text)
        focused = self._focused_node()
        if focused is not None:
            self.nodes[focused]["AXValue"] = self._typed_value(focused, text)

        return True

    def _typed_value(self, focused: str, text: str) -> str:
        """What a field holds after the app typed into it: the app may extend or change the name."""
        if focused != "name":
            return text

        return self.rewrite if self.rewrite is not None else text + (self.extension or "")

    def panel(self, files: Files, language: str = "en", stop=None) -> SavePanel:
        return SavePanel(Reader(self.ax), self.press, self.type_text, stop or self.stop,
                         language=language, files=files, sleep=self.clock.sleep, now=self.clock.now,
                         wall_clock=self.clock.now)

    def _asked(self, element: str, names: tuple) -> None:
        if self.stop_on is not None and self.stop_on in names:
            self.stopped = True

    def _element_press(self, handle: object, action: str) -> None:
        if action != "AXPress":
            return
        self.element_pressed.append(str(handle))
        if handle == "save as item":
            self._open_panel()
        elif handle == "close folder":
            self._close_folder()
        elif handle == "cancel":
            self._cancel()
        elif handle == "replace cancel":
            self._close_replace()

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
        self._focus("name" if self.name_field else "save")
        if self.stop_after == "panel":
            self.stopped = True

    def _close_panel(self) -> None:
        self.panel_open = False
        self._drop("panel")

    def _open_folder(self) -> None:
        if not self.panel_open or self.folder_open:
            return
        if self.steal_window:
            self._steal_window()
            return
        self.folder_open = True
        self.nodes["panel"]["AXChildren"].append("folder")
        self._focus("path")
        self._show("folder")

    def _steal_window(self) -> None:
        self._focus("other field")
        self._show("other window")

    def _enter(self) -> None:
        if self.folder_open:
            if not self.folder_stuck:
                self._close_folder()
            return
        if self.replace_open:
            self._close_replace()
            return
        if self.modal_open:
            self.modal_default += 1
            return
        if self.panel_open and self.replace:
            self._show_replace()
            return
        if self.panel_open and self.modal:
            self._show_modal()
            return
        if self.panel_open and self.panel_closes:
            self._close_panel()

    def _close_folder(self) -> None:
        self.folder_open = False
        if "folder" in self.nodes["panel"]["AXChildren"]:
            self.nodes["panel"]["AXChildren"].remove("folder")
        if not self.reject_folder:
            self.nodes["where"]["AXValue"] = self.nodes["path"]["AXValue"]
        self._settle_after_folder()
        self._show("window")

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
        self.nodes["replace text"]["AXValue"] = f'"{self.nodes["name"]["AXValue"]}" already exists'
        self.nodes["window"]["AXChildren"].append("replace")
        self._focus("replace button")

    def _close_replace(self) -> None:
        self.replace_open = False
        self._drop("replace")

    def _show_modal(self) -> None:
        self.panel_open = False
        self._drop("panel")
        self.modal_open = True
        self.nodes["window"]["AXChildren"].append("modal")
        self._focus("modal button")

    def _cancel(self) -> None:
        self.panel_open = False
        self.folder_open = False
        self.replace_open = False
        self.modal_open = False
        for node in ("panel", "folder", "replace", "modal"):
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
