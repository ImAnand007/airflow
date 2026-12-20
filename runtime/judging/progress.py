from __future__ import annotations

from collections.abc import Callable


class JudgingProgress:
    """Tell a listener while a judge request for the current task is in flight."""

    on_checking: Callable[[bool], None] | None = None

    def _tell_checking(self, is_checking: bool) -> None:
        """Tell whoever listens that a judge request for this task started or ended."""
        if self.on_checking is not None:
            self.on_checking(is_checking)
