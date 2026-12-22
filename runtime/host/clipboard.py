from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import clipboard

_UNRESOLVED_BOARD = object()


class MacClipboard:
    def __init__(self, pasteboard: Any = None,
                 board_factory: Callable[[], Any] | None = None) -> None:
        self._pasteboard = pasteboard
        self._board_factory = board_factory
        self._resolved_board: Any = _UNRESOLVED_BOARD

    def _board(self) -> Any:
        if self._pasteboard is not None:
            return self._pasteboard

        if self._resolved_board is _UNRESOLVED_BOARD or self._resolved_board is None:
            self._resolved_board = self._resolve_board()

        return self._resolved_board

    def _resolve_board(self) -> Any:
        try:
            if self._board_factory is not None:
                return self._board_factory()

            from AppKit import NSPasteboard
            return NSPasteboard.generalPasteboard()
        except Exception:  # noqa: BLE001  an unavailable pasteboard is no clipboard
            return None

    def get(self) -> str | None:
        """The clipboard's text, or None when there is none or it cannot be read."""
        board = self._board()
        if board is None:
            return None

        return clipboard.get(board) or None

    def set(self, text: str) -> bool:
        """Replace the clipboard's contents with `text`; False when that failed."""
        board = self._board()
        if board is None:
            return False

        return clipboard.set(text, board)

    def change_count(self) -> int | None:
        """The pasteboard change counter, or None when it cannot be read."""
        board = self._board()
        if board is None:
            return None

        return clipboard.change_count(board)

    def holds_more_than_text(self) -> bool:
        """Whether the clipboard holds a file, a picture or anything else that is not a plain text."""
        board = self._board()
        if board is None:
            return False

        return clipboard.holds_more_than_text(board)
