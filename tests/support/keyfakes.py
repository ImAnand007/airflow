"""Where the keyboard is: a live accessibility backend, a reader over it and a quiet executor.

The handles are opaque and compare by value, the attributes come back the way the host hands
them over (one dict holding every name that was asked for), and the keys never reach the system.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

from runtime import host
from runtime.executor import Executor
from runtime.safety import ActionPolicy, AllowAll
from runtime.snapshot import Element, Snapshot

APP = {"name": "App", "bundle_id": "com.apple.Notes", "pid": 1}


class Handle:
    """An accessibility handle as the host hands it over: two of them for the same element are
    equal without being the same object."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Handle) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)

    def __repr__(self) -> str:
        return f"Handle({self.name})"


class LiveAX:
    """The live accessibility backend: a node per handle, and the element the app says has the
    keyboard, read the way the AX C functions are read."""

    def __init__(self) -> None:
        self.nodes: dict[object, dict] = {}
        self.focus: object = None
        self.sets: list[tuple] = []

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedUIElement":
            return self.focus
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)

    def attrs(self, handle: object, names: list[str]) -> dict:
        node = self.nodes.get(handle, {})
        return {name: node.get(name) for name in names}

    def set_attr(self, handle: object, name: str, value: object) -> int:
        self.sets.append((handle, name, value))
        self.nodes.setdefault(handle, {})[name] = value
        return 0

    def says(self, handle: object, **attributes: object) -> None:
        """What the app says about one of its elements right now."""
        self.nodes.setdefault(handle, {}).update(attributes)


class LiveReader:
    """The reader over the live backend, with the app in front."""

    def __init__(self) -> None:
        self.ax = LiveAX()

    def front(self) -> dict:
        return dict(APP)


class Board:
    """A clipboard the executor reads and writes."""

    def __init__(self, text: str = "", holds_file: bool = False) -> None:
        self.text = text
        self.holds_file = holds_file
        self.revision = 0

    def get(self) -> str:
        return self.text

    def set(self, text: str) -> bool:
        self.text = text
        self.revision += 1
        return True

    def change_count(self) -> int:
        return self.revision

    def holds_more_than_text(self) -> bool:
        return self.holds_file


@contextmanager
def clipboard(text: str = "", holds_file: bool = False) -> Iterator[Board]:
    """Hold `text`, and maybe a file or a picture, on a clipboard installed on the host for one test."""
    board = Board(text, holds_file)
    host.set_host(SimpleNamespace(clipboard=board))
    try:
        yield board
    finally:
        host.set_host(None)


class Keyboard(Executor):
    """An executor whose keys never reach the system: it records what it would type and press."""

    def __init__(self, reader, confirmer: ActionPolicy | None = None) -> None:
        super().__init__(reader, confirmer or AllowAll())
        self.typed: list[str] = []
        self.pressed: list[str] = []

    @staticmethod
    def _secure() -> bool:
        return False

    def _type_text(self, text: str) -> bool:
        self.typed.append(text)
        return True

    def _press(self, combo: str) -> bool:
        self.pressed.append(combo)
        return True


def field(identifier: int = 1, label: str = "Buscar", handle: object = "field", **attributes) -> Element:
    """A text field of the window, as the read saw it."""
    return Element(id=identifier, role="AXTextField", kind="textfield", label=label, handle=handle, **attributes)


def row(identifier: int = 1, handle: object = "row") -> Element:
    """A row the read calls focused although the app says the keyboard is elsewhere."""
    return Element(id=identifier, role="AXRow", kind="row", label="documento.txt", handle=handle, focused=True)


def button(identifier: int, label: str, handle: object, **attributes) -> Element:
    """A button of the window, as the read saw it."""
    return Element(id=identifier, role="AXButton", kind="button", label=label, handle=handle, **attributes)


def snapshot(*elements: Element) -> Snapshot:
    """The window as the read saw it."""
    return Snapshot(app=dict(APP), elements=list(elements))
