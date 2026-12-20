"""The memory settings: MLX's reserve is capped once, from data, and the prefilter runs where data says."""
import sys
import types
from typing import Callable

import pytest

from runtime import mem, preferences


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()



def fake_mlx(monkeypatch):
    calls = []
    core = types.SimpleNamespace(set_cache_limit=lambda n: calls.append(n))
    pkg = types.ModuleType("mlx")
    pkg.core = core
    monkeypatch.setitem(sys.modules, "mlx", pkg)
    monkeypatch.setitem(sys.modules, "mlx.core", core)
    monkeypatch.setattr(mem, "_DONE", False)
    return calls


def test_the_reserve_is_capped_once_for_the_process(monkeypatch):
    calls = fake_mlx(monkeypatch)
    monkeypatch.setattr(mem, "settings", lambda: {"mlx_cache_mb": 128})
    mem.tune_mlx()
    mem.tune_mlx()
    assert calls == [128 * 1024 * 1024]


def test_minus_one_leaves_mlx_as_it_is(monkeypatch):
    calls = fake_mlx(monkeypatch)
    monkeypatch.setattr(mem, "settings", lambda: {"mlx_cache_mb": -1})
    mem.tune_mlx()
    assert calls == []


def test_an_mlx_that_cannot_be_tuned_does_not_stop_a_model_from_loading(monkeypatch):
    fake_mlx(monkeypatch)

    def refuse(n):
        raise RuntimeError("not in this version")

    sys.modules["mlx.core"].set_cache_limit = refuse
    monkeypatch.setattr(mem, "settings", lambda: {})
    mem.tune_mlx()                                         # no exception


def test_the_shipped_settings_are_the_measured_ones():
    assert mem.settings().get("mlx_cache_mb") == 128
    assert mem.prefilter_device() == "cpu"


def test_the_prefilter_asks_where_to_run():
    import inspect

    from action import prefilter
    src = inspect.getsource(prefilter.Prefilter.__init__)
    assert "mem.prefilter_device()" in src


class FakeClock:
    """A clock the test moves by hand, so no test sleeps on the countdown."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeTimer:
    """A timer that only runs when the test calls `fire`, with threading.Timer's interface."""

    def __init__(self, interval: float, function):
        self.interval = interval
        self.function = function
        self.daemon = False
        self.cancelled = False

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True


def idle(release: Callable[[], None], after_s: float) -> tuple[mem.IdleRelease, FakeClock, list[FakeTimer]]:
    clock = FakeClock()
    timers: list[FakeTimer] = []

    def timer(interval, function):
        made = FakeTimer(interval, function)
        timers.append(made)
        return made

    return mem.IdleRelease(release, after_s, timer=timer, clock=clock), clock, timers


def test_the_release_fires_once_after_the_time():
    fired = []
    subject, clock, timers = idle(lambda: fired.append(1), 10.0)

    subject.touch()
    clock.advance(10.0)
    timers[0].function()
    timers[0].function()                       # a second fire of the same timer is not a second release

    assert fired == [1]


def test_a_touch_restarts_the_countdown():
    fired = []
    subject, clock, timers = idle(lambda: fired.append(1), 10.0)

    subject.touch()
    clock.advance(4.0)
    subject.touch()
    assert timers[0].cancelled and len(timers) == 2

    timers[0].function()                       # the stale timer: only 4 s since the second touch
    assert fired == []

    clock.advance(10.0)                        # a full 10 s since the second touch
    timers[1].function()
    assert fired == [1]


def test_cancel_stops_the_release():
    fired = []
    subject, clock, timers = idle(lambda: fired.append(1), 10.0)

    subject.touch()
    subject.cancel()
    clock.advance(60.0)
    timers[0].function()

    assert fired == []


def test_zero_means_never():
    fired = []
    subject, clock, timers = idle(lambda: fired.append(1), 0.0)

    subject.touch()
    clock.advance(60.0)
    subject.touch()

    assert timers == [] and fired == []


def test_the_shipped_idle_time_is_ten_minutes():
    assert mem.idle_release_seconds() == 600.0


def test_the_person_can_keep_the_models_loaded(tmp_path):
    preferences.save(preferences.Preferences(idle_release=False), str(tmp_path / "settings.json"))

    assert mem.idle_release_seconds() == 0.0


def test_keeping_the_models_loaded_is_the_persons_choice_not_the_shipped_seconds(tmp_path):
    preferences.save(preferences.Preferences(idle_release=True), str(tmp_path / "settings.json"))

    assert mem.idle_release_seconds() == 600.0
