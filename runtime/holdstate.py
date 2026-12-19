from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HoldPress:
    cancelled: bool = False

    def cancel(self) -> None:
        """Mark this press as a shortcut rather than speech."""
        self.cancelled = True
