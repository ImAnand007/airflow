from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree, copydispatch
from runtime.snapshot import Element, Snapshot

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1, "path": "/Applications/Notes.app"}


class FakeAX:
    def __init__(self, focused: object = None) -> None:
        self.focused = focused

    def app_element(self, pid: int) -> str:
        return f"app{pid}"

    def attr_raw(self, handle: object, name: str) -> object:
        return self.focused


class FakeReader:
    def __init__(self, ax: object | None = None, front: dict | None = None) -> None:
        self.ax = ax
        if front is not None:
            self.front = lambda: dict(front)


class FakeHost:
    def __init__(self, reader: object, refused: set[object] | None = None) -> None:
        self.reader = reader
        self.dry_run = False
        self.refused = refused or set()

    def _secure(self) -> bool:
        return False

    def _live_attrs(self, handle: object, names: list[str] | None = None) -> dict[str, object]:
        return {}

    def _copy_live_refused(self, element: Element | None, snapshot: Snapshot | None) -> bool:
        return copydispatch.live_refused(self, element, snapshot)

    def _copy_handle_refused(self, handle: object) -> bool:
        return handle in self.refused


@pytest.fixture(autouse=True)
def clean_context_menu() -> Iterator[None]:
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


def element(handle: object = "copy") -> Element:
    return Element(id=2, role="AXButton", kind="button", label="Copy", handle=handle,
                   frame=[100.0, 50.0, 60.0, 20.0])


def snapshot(app: dict | None = None) -> Snapshot:
    return Snapshot(app=dict(app or APP), elements=[])


def test_live_refused_refuses_when_the_focused_app_cannot_be_resolved() -> None:
    host = FakeHost(FakeReader(ax=FakeAX()))

    assert copydispatch.live_refused(host, element(), snapshot(app={"name": "Notes"})) is True


def test_live_refused_refuses_when_live_accessibility_is_unavailable() -> None:
    host = FakeHost(FakeReader(ax=None))

    assert copydispatch.live_refused(host, element(), snapshot()) is True


def test_live_refused_allows_a_readable_benign_focus() -> None:
    host = FakeHost(FakeReader(ax=FakeAX(focused="field")))

    assert copydispatch.live_refused(host, element(), snapshot()) is False


def test_live_refused_refuses_a_protected_live_focus() -> None:
    host = FakeHost(FakeReader(ax=FakeAX(focused="secret")), refused={"secret"})

    assert copydispatch.live_refused(host, element(), snapshot()) is True
