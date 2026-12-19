"""Startup: the service loads its models at the same time, and warms the planner when speech starts.

Fakes only: the three model loaders and the cloud planner are replaced, so no model, no network
and no Mac is touched (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from runtime import capacity
from runtime.service import PLANNER_WARM_INTERVAL_IN_SECONDS, Service


@contextmanager
def capacity_policy(gigabytes: int) -> Iterator[None]:
    previous = capacity._current
    capacity._current = capacity.settings(lambda: gigabytes * capacity.GIGABYTE)
    try:
        yield
    finally:
        capacity._current = previous


class FakeBrain:
    cloud = False


class LoadingService(Service):
    """A service whose three model loaders are fakes that record when each one ran."""

    def __init__(self, delay_in_seconds: float = 0.1, fail_loader: str | None = None):
        super().__init__(overlay=False)
        self.delay_in_seconds, self.fail_loader = delay_in_seconds, fail_loader
        self.spans: dict[str, tuple[float, float]] = {}
        self.finished: list[str] = []
        self.lock = threading.Lock()
        self.is_selector_trained = True

    def _run(self, name: str, result: object) -> object:
        started = time.monotonic()
        time.sleep(self.delay_in_seconds)
        ended = time.monotonic()
        with self.lock:
            self.spans[name] = (started, ended)
            self.finished.append(name)
        if name == self.fail_loader:
            raise RuntimeError(f"{name} did not load")
        return result

    def _load_selector(self) -> object:
        return self._run("selector", FakeBrain())

    def _load_trigger(self) -> object:
        return self._run("trigger", object())

    def _load_speech(self) -> object:
        return self._run("speech", object())

    def _selector_is_trained(self) -> bool:
        return self.is_selector_trained


def test_the_models_load_at_the_same_time():
    with capacity_policy(24):
        service = LoadingService(delay_in_seconds=0.2)

        service._load_models()

    starts = [started for started, _ in service.spans.values()]
    ends = [ended for _, ended in service.spans.values()]
    assert set(service.spans) == {"selector", "trigger", "speech"}
    assert max(starts) < min(ends)


def test_the_models_load_one_after_another_on_a_low_memory_mac():
    with capacity_policy(8):
        service = LoadingService(delay_in_seconds=0.05)

        service._load_models()

    assert service.finished == ["selector", "trigger", "speech"]
    selector_started, selector_ended = service.spans["selector"]
    trigger_started, trigger_ended = service.spans["trigger"]
    speech_started, _speech_ended = service.spans["speech"]
    assert selector_started < selector_ended <= trigger_started < trigger_ended <= speech_started


def test_a_failing_loader_fails_the_build_after_the_others_are_joined():
    with capacity_policy(24):
        service = LoadingService(delay_in_seconds=0.1, fail_loader="selector")

        with pytest.raises(RuntimeError, match="selector did not load"):
            service._load_models()

    assert set(service.finished) == {"selector", "trigger", "speech"}


def test_the_untrained_selector_warning_reaches_the_service():
    service = LoadingService()
    service.brain_name = "local"
    service.is_selector_trained = False

    with capacity_policy(8):
        service._load_models()

    assert any("trained selector is not installed" in warning for warning in service.warnings)


class FakePlanner:
    def __init__(self):
        self.warmed = 0
        self.warmed_once = threading.Semaphore(0)

    def warm(self) -> None:
        self.warmed += 1
        self.warmed_once.release()


def service_with_planner(planner: FakePlanner | None) -> Service:
    service = Service(overlay=False)
    cloud = None if planner is None else SimpleNamespace(brain=planner)
    service.live = SimpleNamespace(cloud=cloud)
    return service


def test_the_service_opens_the_planner_connection_when_listening_starts():
    planner = FakePlanner()
    service = service_with_planner(planner)

    service._emit("state", {"value": "listening"})

    assert planner.warmed_once.acquire(timeout=2)
    assert planner.warmed == 1


def test_the_service_does_not_warm_without_a_cloud_planner():
    service = service_with_planner(None)

    service._emit("state", {"value": "listening"})

    assert service._last_warm == 0.0


def test_the_service_warms_at_most_once_within_the_interval():
    planner = FakePlanner()
    service = service_with_planner(planner)

    service._emit("state", {"value": "listening"})
    assert planner.warmed_once.acquire(timeout=2)

    service._emit("state", {"value": "listening"})

    assert not planner.warmed_once.acquire(timeout=0.1)
    assert planner.warmed == 1


def test_the_service_warms_again_after_the_interval():
    planner = FakePlanner()
    service = service_with_planner(planner)
    service._emit("state", {"value": "listening"})
    assert planner.warmed_once.acquire(timeout=2)

    service._last_warm = time.monotonic() - PLANNER_WARM_INTERVAL_IN_SECONDS - 1
    service._emit("state", {"value": "listening"})

    assert planner.warmed_once.acquire(timeout=2)
    assert planner.warmed == 2
