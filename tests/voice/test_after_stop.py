from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from runtime.audio import CHUNK
from runtime.errors import Interrupted
from runtime.intelligence.dispatch import Dispatch
from runtime.listening import listen
from tests.planning.test_silentreply import Account, Service
from tests.support.live_audio import Sentences
from tests.voice.test_recovery_after_failure import FakeLive, FakeReport

SILENCE, VOICE = (np.full(CHUNK, level, dtype=np.float32) for level in (0.0, 0.1))
BREATH_IN_SECONDS = 0.25     # from the stop to the next word
LONGEST_BREATH_IN_SECONDS = 2.5     # on a machine that is busy with something else


class Loudness:
    quiet_ms, speech_end_time, in_speech = 0.0, None, False

    def feed(self, chunk: np.ndarray) -> str | None:
        was_speech, self.in_speech = self.in_speech, bool(chunk.any())
        return {(False, True): "start", (True, False): "end"}.get((was_speech, self.in_speech))

    def reset(self) -> None:
        self.in_speech = False


class Planned(FakeLive):
    """A command that asks a cloud planner and waits for all of its reply."""

    def __init__(self, dispatch: Dispatch, account: Account) -> None:
        super().__init__()
        self.dispatch, self.ex.stop = dispatch, account.stop

    def finish(self, command: str, lang: str, t_end: float | None = None) -> FakeReport:
        with self.long_running.held():
            try:
                self.finished += [action.line() for action in self.dispatch.plan(lang, command, None, [])]
            except Interrupted:
                self.finished.append("stopped")

        return FakeReport(command)


def test_what_is_said_after_a_stop_is_heard_while_the_model_of_the_stopped_task_is_still_silent(tmp_path: Path) -> None:
    account, service = Account(tmp_path), Service()
    live = Planned(account.dispatch(service.chat()), account)

    def microphone() -> Iterator[np.ndarray]:
        yield from (VOICE, VOICE, SILENCE)
        while not service.asked.is_set():
            time.sleep(0.01)
            yield SILENCE
        account.stop.set()
        stopped_at = time.monotonic()
        while time.monotonic() - stopped_at < (BREATH_IN_SECONDS if live.finished else LONGEST_BREATH_IN_SECONDS):
            time.sleep(0.01)
            yield SILENCE
        yield from (VOICE, VOICE, VOICE, SILENCE)

    heard = [report.transcript for report in listen(microphone(), Sentences("open notes", "open mail"), live, "en",
                                                    endpointer_factory=Loudness)]
    is_still_silent = not service.silence.is_set()
    service.silence.set()
    account.measurement.close()

    assert heard == ["open notes", "open mail"] and is_still_silent
    assert live.finished == ["stopped", "wait"]
