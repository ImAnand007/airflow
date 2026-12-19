from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from tests.support.clipboard_guard import ClipboardGuard
from runtime import clipboard, host
from runtime.host.clipboard import MacClipboard


class RevisionPasteboard:
    def __init__(self, revision: Any = 0, boom: bool = False) -> None:
        self.revision = revision
        self.boom = boom
        self.text_reads = 0
        self.revision_reads = 0

    def changeCount(self) -> Any:
        self.revision_reads += 1
        if self.boom:
            raise RuntimeError("no pasteboard")

        return self.revision

    def stringForType_(self, kind: str) -> Any:
        self.text_reads += 1
        if self.boom:
            raise RuntimeError("no pasteboard")

        return ""


class RevisionClipboard:
    def __init__(self, revision: Any = 0, boom: bool = False) -> None:
        self.revision = revision
        self.boom = boom

    def change_count(self) -> Any:
        if self.boom:
            raise RuntimeError("no clipboard")

        return self.revision


class BrokenHost:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"host.{name} should not be touched")


@pytest.fixture(autouse=True)
def restore_host() -> Iterator[None]:
    host.set_host(None)
    yield
    host.set_host(None)


def _use_clipboard(fake: RevisionClipboard) -> RevisionClipboard:
    host.set_host(SimpleNamespace(clipboard=fake))
    return fake


def test_change_count_reads_the_revision_from_the_host_clipboard() -> None:
    _use_clipboard(RevisionClipboard(7))

    assert clipboard.change_count() == 7


def test_change_count_returns_none_when_the_host_clipboard_has_no_revision() -> None:
    host.set_host(SimpleNamespace(clipboard=object()))

    assert clipboard.change_count() is None


def test_change_count_returns_none_when_the_host_clipboard_raises() -> None:
    _use_clipboard(RevisionClipboard(boom=True))

    assert clipboard.change_count() is None


def test_change_count_never_raises_for_a_broken_host() -> None:
    host.set_host(BrokenHost())

    assert clipboard.change_count() is None


@pytest.mark.parametrize("revision", [True, False, "7", 7.0, None, -1])
def test_change_count_rejects_malformed_host_revisions(revision: Any) -> None:
    _use_clipboard(RevisionClipboard(revision))

    assert clipboard.change_count() is None


def test_change_count_reads_an_explicit_pasteboard_without_reading_its_text() -> None:
    board = RevisionPasteboard(4)

    assert clipboard.change_count(board) == 4
    assert board.revision_reads == 1
    assert board.text_reads == 0


@pytest.mark.parametrize("revision", [True, False, "4", 4.5, None, -2])
def test_change_count_rejects_malformed_pasteboard_revisions(revision: Any) -> None:
    assert clipboard.change_count(RevisionPasteboard(revision)) is None


def test_change_count_returns_none_when_the_pasteboard_has_no_revision() -> None:
    assert clipboard.change_count(object()) is None


def test_mac_clipboard_reads_the_revision_without_reading_text() -> None:
    board = RevisionPasteboard(3)
    adapter = MacClipboard(board)

    assert adapter.change_count() == 3
    assert board.revision_reads == 1
    assert board.text_reads == 0


def test_mac_clipboard_change_count_is_none_when_the_factory_returns_no_board() -> None:
    adapter = MacClipboard(board_factory=lambda: None)

    assert adapter.change_count() is None


def test_mac_clipboard_change_count_is_none_when_the_factory_raises() -> None:
    def make_failing_board() -> Any:
        raise RuntimeError("no pasteboard")

    adapter = MacClipboard(board_factory=make_failing_board)

    assert adapter.change_count() is None


def test_mac_clipboard_change_count_is_none_when_the_board_raises() -> None:
    assert MacClipboard(RevisionPasteboard(boom=True)).change_count() is None


def test_clipboard_guard_keeps_a_stable_revision_that_changes_on_set() -> None:
    guard = ClipboardGuard()
    first_revision = guard.change_count()
    assert isinstance(first_revision, int)

    assert guard.change_count() == first_revision
    assert guard.set("hola") is True
    assert guard.change_count() == first_revision + 1
    assert guard.change_count() == first_revision + 1
