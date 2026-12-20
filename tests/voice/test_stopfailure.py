from __future__ import annotations

import numpy as np
import pytest

from runtime.hush import StopListener
from runtime.phase import LongPhase
from runtime.stopflag import StopFlag
from transcription.base import CHUNK, Update


class BrokenHearing:
    def __init__(self, failure: str) -> None:
        self.failure = failure

    def _check(self, stage: str) -> None:
        if self.failure == stage:
            raise RuntimeError("private content")

    def stream(self) -> BrokenHearing:
        self._check("start")
        return self

    def defer_until_finish(self, maximum_samples: int) -> None:
        self._check("setup")

    def feed(self, chunk: np.ndarray) -> list[Update]:
        self._check("feed")
        return []

    def finish(self) -> Update:
        self._check("finish")
        return Update(0.5, "")


@pytest.mark.parametrize("stage", ["start", "setup", "feed", "finish"])
def test_stop_decoder_failure_cancels_the_task_without_disclosing_content(
    stage: str, capsys: pytest.CaptureFixture[str],
) -> None:
    phase, stop = LongPhase(), StopFlag()
    listener = StopListener(BrokenHearing(stage), phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(np.full(CHUNK, 0.2, dtype=np.float32), True)
        listener.hear(np.zeros(CHUNK, dtype=np.float32), False)

    assert stop.is_set() and stop.revision() == 1
    notice = capsys.readouterr().err
    assert "RuntimeError" in notice and "private content" not in notice


def test_an_empty_successful_transcript_does_not_cancel_anything() -> None:
    phase, stop = LongPhase(), StopFlag()
    listener = StopListener(BrokenHearing("never"), phase, stop)
    with phase.held():
        for _ in range(4):
            listener.hear(np.full(CHUNK, 0.2, dtype=np.float32), True)
        listener.hear(np.zeros(CHUNK, dtype=np.float32), False)

    assert not stop.is_set()
