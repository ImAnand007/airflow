from __future__ import annotations

from typing import TYPE_CHECKING

from .. import longtask
from ..chain import ends_for_closed_window
from .completion import Completion
from .desk import Desk
from .evidence import EvidenceRequest

if TYPE_CHECKING:
    from ..look import PictureRequest
    from ..progress.tracker import Progress
    from ..session_types import Report
    from ..snapshot import Snapshot
    from .early import EarlyDone


class JudgedSession:
    brain: object
    reader: object
    ex: object
    chain_settle_s: float
    chain_confirm_s: float
    _judging: Desk | None = None

    @property
    def judging(self) -> Desk:
        """This session's one judge desk, built from its planner on first use."""
        if self._judging is None:
            self._judging = Desk(self.brain)

        judge = self._judging.judge()
        if judge is not None:
            judge.on_checking = self._tell_checking

        return self._judging

    def record_judging(self, report: Report) -> None:
        """Keep what the judge cost in this report, without building a judge it never used."""
        if self._judging is not None:
            self._judging.record(report)

    def _verify_completion(self, progress: Progress, snapshot: Snapshot, pressed: object,
                           pictures: PictureRequest | None) -> bool:
        """Check the last action locally before accepting a same-reply done."""
        report = progress.report
        if self.ex.stop.is_set() or ends_for_closed_window(report):
            report.stopped = True
            return False

        self.reader.pump(self.chain_settle_s)
        fresh = self._once_it_answers(self._read_front(None), pressed)
        if longtask.signature(snapshot) == longtask.signature(fresh) and not self.ex.stop.is_set():
            self.reader.pump(self.chain_confirm_s)
            fresh = self._once_it_answers(self._read_front(None), pressed)
        if self.ex.stop.is_set() or ends_for_closed_window(report):
            report.stopped = True
            return False

        is_private = self._is_private_front(fresh, True)
        picture = None
        if progress.current and progress.current.pixels and pictures and pictures.screen.is_enabled():
            if not is_private:
                picture = pictures.take(fresh)

        return self._observe(progress, fresh, picture) and self.judging.complete(
            Completion(progress, EvidenceRequest(report, fresh, picture), is_private))


def early_for(session: JudgedSession, evidence: EvidenceRequest, is_allowed: bool) -> EarlyDone | None:
    """Start the early completion check of this round, or None when the round may not ask."""
    if not is_allowed:
        return None

    from .early import start_early

    return start_early(session.judging.judge(), evidence)
