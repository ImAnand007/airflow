from __future__ import annotations

import threading
import time
from collections.abc import Callable

from benchmark.background.judge import judge
from benchmark.background.limits import SAMPLE_INTERVAL_IN_SECONDS
from benchmark.background.schema import (Activation, AppSighting, Probe, Sample, Timeline, UserSwitch, Verdict,
                                         Watched)


class WitnessFailed(RuntimeError):
    pass


class Witness:
    def __init__(self, probe: Probe, watched: Watched, clock: Callable[[], float] = time.monotonic) -> None:
        self._probe, self._watched, self._clock = probe, watched, clock
        self._samples: list[Sample] = []
        self._activations: list[Activation] = []
        self._switches: list[UserSwitch] = []
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._started_at = 0.0
        self._has_activation_history = False
        self._failure: Exception | None = None

    def start(self) -> None:
        """Start sampling the focus and the pointer on a thread of its own."""
        if self._thread is not None:
            raise WitnessFailed("the witness is already watching")

        self._started_at = self._clock()
        self._has_activation_history = self._probe.listen_for_activations(self._note_activation)
        self._thread = threading.Thread(target=self._sample_until_stopped, name="background-witness", daemon=True)
        self._thread.start()

    def declare_user_switch(self, to_pid: int) -> None:
        """Say that the user is about to bring this app to the front: that change is theirs."""
        with self._lock:
            self._switches.append(UserSwitch(self._elapsed(), to_pid))

    def stop(self) -> Verdict:
        """Stop sampling and judge what was seen.

        Raises:
            WitnessFailed: It was never started, or reading the screen raised.
        """
        if self._thread is None:
            raise WitnessFailed("the witness was never started")

        self._stopping.set()
        self._thread.join()
        self._probe.stop_listening()
        if self._failure is not None:
            raise WitnessFailed(f"the witness stopped reading the screen: {self._failure}") from self._failure

        with self._lock:
            timeline = Timeline(self._watched, tuple(self._samples), tuple(self._activations), tuple(self._switches),
                                self._has_activation_history)
        return judge(timeline)

    def _elapsed(self) -> float:
        return self._clock() - self._started_at

    def _note_activation(self, app: AppSighting) -> None:
        with self._lock:
            self._activations.append(Activation(self._elapsed(), app))

    def _sample_until_stopped(self) -> None:
        try:
            self._sample_every_interval()
        except Exception as error:  # noqa: BLE001  relayed by stop(): a blind witness fails its task
            self._failure = error

    def _sample_every_interval(self) -> None:
        while True:
            began = self._clock()
            sample = Sample(self._elapsed(), self._probe.read())
            with self._lock:
                self._samples.append(sample)

            spent = self._clock() - began
            if self._stopping.wait(max(0.0, SAMPLE_INTERVAL_IN_SECONDS - spent)):
                return
