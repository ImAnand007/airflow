from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .completion import Completion
from .evidence import EvidenceRequest
from .staleness import Change

if TYPE_CHECKING:
    from ..progress.tracker import Progress
    from .desk import Desk


class JudgingProgress:
    """Ask the judge's checks while telling a listener that one is in flight."""

    judging: Desk
    on_checking: Callable[[bool], None] | None = None
    _is_checking = False

    def _tell_checking(self, is_checking: bool) -> None:
        """Tell whoever listens, once per change, that a judge request is in flight."""
        if is_checking == self._is_checking:
            return

        self._is_checking = is_checking
        if self.on_checking is not None:
            self.on_checking(is_checking)

    def _judged_completion(self, progress: Progress | None, evidence: EvidenceRequest, is_private: bool) -> bool:
        """Ask the judge whether a declared done needs another turn, while the client is told of the check."""
        self._tell_checking(True)
        try:
            return self.judging.complete(Completion(progress, evidence, is_private))
        finally:
            self._tell_checking(False)

    def _judged_replan(self, change: Change, is_private: bool) -> bool | None:
        """Ask the judge whether an unexpected change needs a new plan, while the client is told of the check."""
        self._tell_checking(True)
        try:
            return self.judging.replan(change, is_private)
        finally:
            self._tell_checking(False)
