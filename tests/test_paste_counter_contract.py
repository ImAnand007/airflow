from __future__ import annotations

import threading
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from runtime import clipboard, host, pasteguard
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.consent import Consent, Risk
from runtime.host.clipboard import MacClipboard
from runtime.result import DONE, STALE, Result
from runtime.stopflag import StopFlag


class FakeBoard:
    def __init__(self, revision: object = 0, unreadable: bool = False) -> None:
        self.revision = revision
        self.unreadable = unreadable

    def stringForType_(self, kind: str) -> str:
        return "hola"

    def changeCount(self) -> object:
        if self.unreadable:
            raise RuntimeError("no change count")

        return self.revision


class FakePasteHost:
    def __init__(self, board: FakeBoard) -> None:
        self.consent = Consent()
        self.stop = StopFlag()
        self._ctx = threading.local()
        self.board = board
        self.asked: list[Risk] = []
        self.shortcuts: list[str] = []

    def _ask(self, risk: Risk, lang_code: str) -> bool:
        self.asked.append(risk)
        return True

    def _focus(self, action: Action, element: Element, snapshot: Snapshot | None,
               risk: Risk | None) -> tuple[str | None, Result | None]:
        return None, None

    def _secure(self) -> bool:
        return True

    def _verify_input(self, element: Element | None, snapshot: Snapshot | None,
                      line: str) -> Result | None:
        return None

    def _send_shortcut(self, action: Action, risk: Risk | None) -> Result:
        self.shortcuts.append(action.line())
        return Result(DONE, action.line(), risk=risk.kind if risk else None)


class ChangingPasteHost(FakePasteHost):
    def _ask(self, risk: Risk, lang_code: str) -> bool:
        self.board.revision = "0"
        return super()._ask(risk, lang_code)


@pytest.fixture(autouse=True)
def restore_host() -> Iterator[None]:
    host.set_host(None)
    yield
    host.set_host(None)


def _install_board(board: FakeBoard) -> FakePasteHost:
    host.set_host(SimpleNamespace(clipboard=MacClipboard(board)))
    return FakePasteHost(board)


def _secure_paste(paste_host: FakePasteHost) -> Result:
    request = pasteguard.PasteRequest(parse_line("paste"), None, None, None)
    return pasteguard.perform_paste(paste_host, request)


def test_change_count_accepts_zero_as_a_valid_board_revision() -> None:
    paste_host = _install_board(FakeBoard(revision=0))

    assert clipboard.change_count() == 0
    assert pasteguard.capture_revision() == pasteguard.PasteRevision(0)

    result = _secure_paste(paste_host)

    assert result.status == DONE
    assert len(paste_host.asked) == 1
    assert paste_host.shortcuts == ["paste"]


@pytest.mark.parametrize("revision", [0.0, float("nan"), float("inf"), [], {}, b"0"])
def test_untrusted_invalid_board_change_counts_are_unavailable(revision: object) -> None:
    _install_board(FakeBoard(revision=revision))

    assert clipboard.change_count() is None
    assert pasteguard.capture_revision() is None


@pytest.mark.parametrize(("revision", "unreadable"), [("1", False), (None, True)])
def test_a_secure_paste_refuses_an_invalid_or_unreadable_board_before_asking(
    revision: object, unreadable: bool
) -> None:
    paste_host = _install_board(FakeBoard(revision=revision, unreadable=unreadable))

    result = _secure_paste(paste_host)

    assert result.status == STALE
    assert result.detail == pasteguard.UNAVAILABLE
    assert paste_host.asked == []
    assert paste_host.shortcuts == []


def test_a_secure_paste_rejects_a_revision_that_becomes_invalid_after_approval() -> None:
    board = FakeBoard(revision=0)
    _install_board(board)
    paste_host = ChangingPasteHost(board)

    result = _secure_paste(paste_host)

    assert result.status == STALE
    assert result.detail == pasteguard.CHANGED
    assert len(paste_host.asked) == 1
    assert paste_host.shortcuts == []
