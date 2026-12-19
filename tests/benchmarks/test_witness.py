"""The witness's own thread, replaying scripted screens, and the real probe's pure parts."""
from __future__ import annotations

import threading
import time

import pytest

from benchmark.background import probe
from benchmark.background.limits import SAMPLE_INTERVAL_IN_SECONDS
from benchmark.background.schema import Reading
from benchmark.witness import Witness, WitnessFailed
from tests.support.witness_fakes import (WATCHED, Script, ScriptedProbe, declared_switch, pointer_jitter, pointer_jump, quiet,
                           raised_without_activation, run_of, steal_after_a_declared_switch, steal_between_samples,
                           steal_of_one_sample)


class VirtualClock:
    def __init__(self) -> None:
        self.now_in_seconds = 0.0

    def __call__(self) -> float:
        return self.now_in_seconds

    def advance(self, seconds: float) -> None:
        self.now_in_seconds += seconds


class SignalledProbe(ScriptedProbe):
    def __init__(self, script: Script, clock: VirtualClock) -> None:
        super().__init__(script)
        self._clock = clock
        self.finished = threading.Event()

    def read(self) -> Reading:
        reading = super().read()
        if self.exhausted:
            self.finished.set()
            return reading

        self._clock.advance(SAMPLE_INTERVAL_IN_SECONDS)
        return reading


def watch(script: Script) -> tuple:
    clock = VirtualClock()
    scripted = SignalledProbe(script, clock)
    witness = Witness(scripted, WATCHED, clock=clock)
    scripted.declare = witness.declare_user_switch
    witness.start()

    if not scripted.finished.wait(timeout=10.0):
        witness.stop()
        pytest.fail("the witness did not finish the script")

    return witness.stop(), scripted


@pytest.mark.parametrize("script, is_clean", [
    (quiet(), True), (steal_of_one_sample(), False), (steal_between_samples(), False), (pointer_jitter(), True),
    (pointer_jump(), False), (declared_switch(), True), (raised_without_activation(), False),
    (steal_after_a_declared_switch(), False),
])
def test_the_thread_sees_what_the_script_holds(script, is_clean):
    verdict, scripted = watch(script)

    assert verdict.clean is is_clean
    assert verdict.samples_taken >= len(script.readings) and not scripted.listening


class TimedProbe(ScriptedProbe):
    def __init__(self, script: Script) -> None:
        super().__init__(script)
        self.read_at: list[float] = []
        self.finished = threading.Event()

    def read(self) -> Reading:
        self.read_at.append(time.monotonic())
        reading = super().read()
        if self.exhausted:
            self.finished.set()

        return reading


def test_the_thread_spaces_its_reads_by_the_twenty_millisecond_interval():
    timed = TimedProbe(Script(tuple(run_of(12))))
    witness = Witness(timed, WATCHED)
    witness.start()

    if not timed.finished.wait(timeout=10.0):
        witness.stop()
        pytest.fail("the witness did not finish the script")

    witness.stop()

    gaps = [later - earlier for earlier, later in zip(timed.read_at, timed.read_at[1:])]
    assert min(gaps) >= SAMPLE_INTERVAL_IN_SECONDS * 0.9


def test_a_witness_whose_screen_reads_fail_fails_loudly():
    probe = ScriptedProbe(quiet(), fail_at_read=3)
    witness = Witness(probe, WATCHED)
    witness.start()

    if not probe.failed.wait(timeout=10.0):
        witness.stop()
        pytest.fail("the witness did not reach the failing read")

    with pytest.raises(WitnessFailed, match="did not answer"):
        witness.stop()


def test_a_witness_is_started_once_and_stopped_after_starting():
    witness = Witness(ScriptedProbe(quiet()), WATCHED)
    with pytest.raises(WitnessFailed, match="never started"):
        witness.stop()

    witness.start()
    with pytest.raises(WitnessFailed, match="already watching"):
        witness.start()
    witness.stop()


# --- the real probe's pure parts -----------------------------------------------------------------


def window_record(**overrides) -> dict:
    record = {"kCGWindowLayer": 0, "kCGWindowOwnerPID": 41, "kCGWindowAlpha": 1.0,
              "kCGWindowBounds": {"Width": 800, "Height": 600}, "kCGWindowNumber": 7}
    record.update(overrides)
    return record


def test_the_key_window_is_an_ordinary_window_of_another_process():
    assert probe._is_ordinary_window(window_record(), own_pid=1)
    assert not probe._is_ordinary_window(window_record(kCGWindowLayer=25), own_pid=1)
    assert not probe._is_ordinary_window(window_record(kCGWindowAlpha=0), own_pid=1)
    assert not probe._is_ordinary_window(window_record(kCGWindowBounds={"Width": 40, "Height": 600}), own_pid=1)
    assert not probe._is_ordinary_window(window_record(), own_pid=41)


class FakeInitializable:
    def __init__(self, instance: object) -> None:
        self._instance = instance

    def init(self) -> object:
        return self._instance


class FakeObjectiveC:
    def super(self, owner: type, instance: object) -> FakeInitializable:
        return FakeInitializable(instance)


class FakeObserverBase:
    @classmethod
    def alloc(cls) -> FakeObserverBase:
        return cls()

    def init(self) -> object:
        return self


class FakeObserverRuntime:
    objective_c = FakeObjectiveC()
    base_class = FakeObserverBase


def test_the_activation_observer_hands_every_notification_to_its_callback():
    heard = []
    runtime = FakeObserverRuntime()
    observer = probe._observer_class(runtime).alloc().initWithCallback_(heard.append)

    observer.applicationActivated_("a notification")

    assert heard == ["a notification"] and probe._observer_class(runtime) is type(observer)
