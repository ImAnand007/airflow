"""The service's life cycle and the guards it starts with, with nothing real behind it: a stop has to hold."""
import threading
import time
from types import SimpleNamespace

import pytest

from runtime.safety import StopFlag
from runtime.service import Service
from runtime.stop import EscapeWatcher, GuardSet, TapHealth, disabled_tap_types
from runtime.takeover import TakeoverWatcher


class Slow(Service):
    """A service whose models take a while to load and whose microphone records being opened."""
    def __init__(self):
        super().__init__(overlay=False)
        self.loading, self.opened = threading.Event(), []

    def build(self):
        self.loading.wait(5)

    def _open(self):
        self.opened.append(time.monotonic())


class SlowMicrophone(Slow):
    """A slow service whose microphone records being opened."""
    def _microphone(self, activation) -> list:
        self._open()
        return []


def test_a_stop_during_loading_keeps_the_microphone_closed() -> None:
    svc = SlowMicrophone()
    svc.start()
    thread = svc._thread
    assert thread is not None
    stopping = threading.Thread(target=svc.stop, daemon=True)
    stopping.start()
    assert svc._halt.wait(5)
    assert svc.running
    svc.loading.set()
    thread.join(5)
    stopping.join(5)
    assert not thread.is_alive() and not stopping.is_alive()
    assert svc.opened == [] and not svc.running


def test_start_while_listening_is_a_no_op():
    svc = Slow()
    svc.start()
    first = svc._thread
    svc.start()
    assert svc._thread is first
    svc.loading.set()
    svc.stop()


def test_what_is_said_while_a_password_field_has_the_keyboard_is_not_shown(monkeypatch):
    seen = []
    svc = Service(overlay=False, on_event=lambda kind, data: seen.append((kind, dict(data))))
    monkeypatch.setattr(Service, "_secure", staticmethod(lambda: True))
    svc._emit("transcript", {"text": "mi clave es tucan42", "lang": "es"})
    monkeypatch.setattr(Service, "_secure", staticmethod(lambda: False))
    svc._emit("transcript", {"text": "abrí notas", "lang": "es"})
    assert [d["text"] for _, d in seen] == ["•••", "abrí notas"]


def test_a_start_while_the_previous_listener_is_stopping_is_refused(monkeypatch):
    import runtime.audio as audio
    svc = Slow()
    monkeypatch.setattr(audio, "Mic", lambda: svc._open() or [])
    svc.start()
    first = svc._thread
    svc._halt.set()                              # stop() has been told, and is still loading
    with pytest.raises(RuntimeError):
        svc.start()                              # never a second listener alongside the old one
    assert svc._thread is first and svc.running and svc.stopping
    svc.loading.set()
    first.join(5)
    assert svc.opened == [] and not svc.running


class FakeLive:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


class FakeOverlay:
    def __init__(self) -> None:
        self.stopped = 0
        self.answers: list[str] = []

    def answer(self, text: str) -> None:
        """Record what the overlay displays."""
        self.answers.append(text)

    def stop(self):
        self.stopped += 1


def test_answers_reach_the_overlay_and_the_client() -> None:
    events = []
    service = Service(overlay=False, on_event=lambda kind, fields: events.append((kind, fields)))
    service.overlay = FakeOverlay()
    response = {"text": "42", "lang": "en"}

    service._emit("answer", response)

    assert service.overlay.answers == ["42"]
    assert events == [("answer", response)]


class BuildsSlowly(Service):
    """A build that closes the service, then creates its helpers after the close returned."""
    def __init__(self):
        super().__init__(overlay=False)
        self.loading, self.live, self.overlay = threading.Event(), None, None

    def build(self):
        self.loading.wait(5)
        self.close()
        self.live, self.overlay, self._built = FakeLive(), FakeOverlay(), True

    def _microphone(self, activation) -> list:
        return []


def test_close_during_loading_releases_helpers_created_after_it_returns() -> None:
    svc = BuildsSlowly()
    svc.start()
    thread = svc._thread
    assert thread is not None
    svc.loading.set()
    thread.join(5)
    assert not thread.is_alive() and not svc.running
    assert svc.live is None and svc.overlay is None


class FakeEnable:
    def __init__(self, recovered: bool):
        self.recovered, self.calls = recovered, 0

    def __call__(self) -> bool:
        self.calls += 1
        return self.recovered


class FakeGuardWatcher:
    def __init__(self, is_healthy: bool):
        self.is_healthy = is_healthy


def guard_set(is_escape_healthy: bool = True, is_takeover_healthy: bool | None = True,
              warnings: list[str] | None = None) -> GuardSet:
    takeover = None if is_takeover_healthy is None else FakeGuardWatcher(is_takeover_healthy)
    return GuardSet(stop=StopFlag(), escape=FakeGuardWatcher(is_escape_healthy), takeover=takeover,
                    warnings=warnings or [])


class GuardedService(Service):
    def __init__(self, guards: list[GuardSet]):
        super().__init__(overlay=False)
        self._guard_sets = guards

    def _new_guards(self) -> GuardSet:
        return self._guard_sets.pop(0)


@pytest.fixture(autouse=True)
def clear_the_process_guards():
    previous = Service._guards
    Service._guards = None
    yield
    Service._guards = previous


def test_the_disabled_tap_event_types_come_from_the_platform():
    platform = SimpleNamespace(kCGEventTapDisabledByTimeout=-2, kCGEventTapDisabledByUserInput=-1)

    assert disabled_tap_types(platform) == frozenset({-2, -1})
    assert disabled_tap_types(SimpleNamespace()) == frozenset()


def test_a_disabled_stop_tap_is_enabled_again():
    stop = StopFlag()
    watcher = EscapeWatcher(stop)
    watcher.ok = True
    enable = FakeEnable(True)
    watcher.health = TapHealth(enable)

    watcher.tap_disabled()

    assert enable.calls == 1 and not stop.is_set() and watcher.is_healthy


def test_a_stop_tap_that_cannot_be_enabled_stops_at_once():
    stop = StopFlag()
    watcher = EscapeWatcher(stop)
    watcher.ok = True
    enable = FakeEnable(False)
    watcher.health = TapHealth(enable)

    watcher.tap_disabled()
    watcher.tap_disabled()

    assert enable.calls == 1 and not watcher.is_healthy and stop.is_set()


def test_a_disabled_takeover_tap_is_enabled_again():
    stop = StopFlag()
    watcher = TakeoverWatcher(stop)
    watcher.ok = True
    watcher._release = lambda: 0
    enable = FakeEnable(True)
    watcher.health = TapHealth(enable)

    watcher.tap_disabled()

    assert enable.calls == 1 and not stop.is_set() and watcher.is_healthy


def test_a_takeover_tap_that_cannot_be_enabled_lets_go_and_stops():
    stop, released = StopFlag(), []
    watcher = TakeoverWatcher(stop)
    watcher.ok = True
    watcher._release = lambda: released.append(True) or 0
    watcher.health = TapHealth(FakeEnable(False))

    watcher.tap_disabled()

    assert released == [True] and not watcher.is_healthy and stop.is_set()


def test_a_release_that_fails_still_stops_the_agent():
    def fail() -> int:
        raise RuntimeError("the inputs cannot be released")

    stop = StopFlag()
    watcher = TakeoverWatcher(stop)
    watcher.ok = True
    watcher._release = fail
    watcher.health = TapHealth(FakeEnable(False))

    with pytest.raises(RuntimeError):
        watcher.tap_disabled()

    assert not watcher.is_healthy and stop.is_set()


def test_the_service_reuses_the_guards_it_already_installed():
    guards = guard_set()
    service = GuardedService([guards])

    first = service._install_guards()
    second = service._install_guards()

    assert first == second and Service._guards is guards


def test_a_lost_guard_ends_the_listener_at_its_next_chunk():
    service = GuardedService([guard_set()])
    service._install_guards()
    assert service._is_guarded()

    Service._guards = guard_set(is_escape_healthy=False)

    assert not service._is_guarded()


def test_a_dry_run_listener_does_not_wait_for_a_tap():
    class Dry(Service):
        def _new_guards(self) -> GuardSet:
            raise AssertionError("a dry run must not install an event tap")

    assert Dry(dry_run=True, overlay=False)._is_guarded()


def test_the_service_refuses_to_run_when_a_cached_guard_lost_its_tap():
    lost = guard_set(is_escape_healthy=False, warnings=["the stop key was lost"])
    Service._guards = lost
    service = GuardedService([guard_set()])

    with pytest.raises(PermissionError, match="stop key was lost"):
        service._install_guards()

    assert Service._guards is lost


def test_the_service_refuses_to_run_when_the_stop_key_is_missing():
    service = GuardedService([guard_set(
        is_escape_healthy=False, warnings=["the double-Escape stop key could not be installed"])])

    with pytest.raises(PermissionError, match="double-Escape"):
        service._install_guards()


def test_the_service_refuses_to_run_when_the_takeover_tap_is_missing():
    service = GuardedService([guard_set(
        is_takeover_healthy=None, warnings=["the stop-on-user-input watcher could not be installed"])])

    with pytest.raises(PermissionError, match="stop-on-user-input"):
        service._install_guards()


def test_a_dry_run_installs_no_event_source():
    class NoTaps(Service):
        def _new_guards(self) -> GuardSet:
            raise AssertionError("a dry run must not install an event tap")

    service = NoTaps(dry_run=True, overlay=False)

    stop, takeover = service._install_guards()

    assert takeover is None and not stop.is_set()
