from __future__ import annotations

from dataclasses import dataclass

from .schema import NotificationMetadata, normalize_window

CLOSED_NAMES = frozenset({
    "AXSheetClosed",
    "AXDialogClosed",
    "AXUIElementDestroyed",
})


@dataclass
class DialogState:
    is_open: bool = False
    window: str | None = None

    def apply(self, notification: str, metadata: NotificationMetadata | None) -> None:
        """Apply a dialog creation or closing notification to this process."""
        if notification in CLOSED_NAMES:
            self.is_open = False
            self.window = None
            return
        self.is_open = True
        self.window = normalize_window(metadata.window) if metadata is not None else None

    def closes_on_destroyed(self, notification: str,
                            metadata: NotificationMetadata | None) -> bool:
        """Whether a destroyed element is the unidentified open dialog itself."""
        if notification != "AXUIElementDestroyed" or not self.is_open:
            return False
        if metadata is not None and (metadata.role or metadata.subrole):
            return False
        if metadata is None or metadata.window is None or self.window is None:
            return True
        return metadata.window == self.window
