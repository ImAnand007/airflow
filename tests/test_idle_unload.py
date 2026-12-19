"""Letting the always-loaded models go when idle, and bringing them back when a command comes.

No model, screen, microphone or GPU is touched (AGENTS.md rules 1 and 2): every model class is
built around an injected loading function, and the service runs with fakes and a hand-driven
timer, so the release and ensure bookkeeping is exercised on its own.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Callable

import pytest

from action.mlx_selector import MLXSelector
from action.prefilter import Prefilter
from runtime.mem import IdleRelease
from runtime.service import Service
from transcription.parakeet import ParakeetRedecode


class FakeMX:
    def __init__(self):
        self.cache_cleared = 0

    def clear_cache(self) -> None:
        self.cache_cleared += 1


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeTimer:
    def __init__(self, interval: float, function):
        self.interval = interval
        self.function = function
        self.daemon = False
        self.cancelled = False

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True


class ObservedLock:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._guard = threading.Lock()
        self._entered = 0
        self.contended = threading.Event()

    def __enter__(self) -> "ObservedLock":
        with self._guard:
            self._entered += 1
            if self._entered > 1:
                self.contended.set()
        self._lock.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self._lock.release()


def parakeet_with(load: Callable[[], object]) -> ParakeetRedecode:
    backend = ParakeetRedecode.__new__(ParakeetRedecode)
    backend.model = None
    backend.mx = FakeMX()
    backend._lock = threading.Lock()
    backend._build = load
    return backend


def selector_with(load: Callable[[], object]) -> MLXSelector:
    selector = MLXSelector.__new__(MLXSelector)
    selector.net = None
    selector._static_state = None
    selector.mx = FakeMX()
    selector._lock = threading.RLock()
    selector._build = load
    return selector


def prefilter_with(load: Callable[[], object]) -> Prefilter:
    prefilter = Prefilter.__new__(Prefilter)
    prefilter.net = None
    prefilter._lock = threading.Lock()
    prefilter._build = load
    return prefilter


BUILDERS = [parakeet_with, selector_with, prefilter_with]


@pytest.mark.parametrize("make", BUILDERS, ids=["parakeet", "selector", "prefilter"])
def test_releasing_twice_is_harmless(make):
    subject = make(lambda: object())

    subject.ensure()
    assert subject.release() is True
    assert subject.release() is False


@pytest.mark.parametrize("make", BUILDERS, ids=["parakeet", "selector", "prefilter"])
def test_a_use_after_a_release_loads_the_model_again_once(make):
    loads = []

    def load():
        loads.append(1)
        return object()

    subject = make(load)
    subject.ensure()
    subject.release()
    subject.ensure()

    assert len(loads) == 2


@pytest.mark.parametrize("make", BUILDERS, ids=["parakeet", "selector", "prefilter"])
def test_two_threads_asking_at_once_load_once(make):
    loads = []
    release_load = threading.Event()

    def load():
        loads.append(1)
        assert release_load.wait()
        return object()

    subject = make(load)
    lock = ObservedLock()
    subject._lock = lock
    results = []

    def ensure():
        results.append(subject.ensure())

    threads = [threading.Thread(target=ensure) for _ in range(2)]
    for thread in threads:
        thread.start()
    assert lock.contended.wait()
    release_load.set()
    for thread in threads:
        thread.join()

    assert len(loads) == 1
    assert len(results) == 2
    assert results[0] is results[1]


def test_the_selector_rebuilds_its_static_prompt_cache_after_a_release():
    selector = selector_with(lambda: None)
    built = []

    def build():
        built.append(1)
        selector.net = object()
        selector._static_state = ["cache"]
        return selector.net

    selector._build = build
    first = selector.ensure()
    selector.release()

    assert selector._static_state is None

    second = selector.ensure()

    assert selector._static_state == ["cache"]
    assert first is not second and len(built) == 2


# ------------------------------------------------------------------ the service

class FakeModel:
    """A model that only counts what was asked of it, and wakes the test when it is ensured."""

    def __init__(self):
        self.released = 0
        self.ensured = 0
        self.warmed = threading.Event()

    def release(self) -> bool:
        self.released += 1
        return True

    def ensure(self):
        self.ensured += 1
        self.warmed.set()
        return self


class IdleService(Service):
    """A service whose models are fakes and whose idle timer the test drives by hand."""

    def __init__(self):
        super().__init__(overlay=False)
        self.backend = FakeModel()
        self.brain = FakeModel()
        self.brain.pre = FakeModel()
        self.models = [self.backend, self.brain, self.brain.pre]
        self.live = SimpleNamespace(session=SimpleNamespace(brain=self.brain))
        self.clock = FakeClock()
        self.timers: list[FakeTimer] = []
        self._idle_release = IdleRelease(self._release_idle_models, 10.0,
                                         timer=self._make_timer, clock=self.clock)

    def _make_timer(self, interval, function) -> FakeTimer:
        timer = FakeTimer(interval, function)
        self.timers.append(timer)
        return timer


def test_the_three_models_are_released_after_a_long_silence():
    service = IdleService()

    service._emit("state", {"value": "idle"})
    service.clock.advance(10.0)
    service.timers[0].function()

    assert [model.released for model in service.models] == [1, 1, 1]


def test_a_command_keeps_the_models():
    service = IdleService()

    service._emit("state", {"value": "idle"})
    service._emit("state", {"value": "listening"})
    service.clock.advance(60.0)
    service.timers[0].function()

    assert [model.released for model in service.models] == [0, 0, 0]


def test_listening_starts_bringing_the_models_back():
    service = IdleService()
    for model in service.models:
        model.release()

    service._emit("state", {"value": "listening"})

    for model in service.models:
        assert model.warmed.wait()
    assert [model.ensured for model in service.models] == [1, 1, 1]


def test_nothing_is_released_after_close():
    service = IdleService()

    service._emit("state", {"value": "idle"})
    service.close()
    service.clock.advance(60.0)
    service.timers[0].function()

    assert service.timers[0].cancelled
    assert [model.released for model in service.models] == [0, 0, 0]
