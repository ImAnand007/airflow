import io

from runtime import mem, wire
from runtime.server import Server
from runtime.service import Service
from tests.support.server_fakes import FakeSettings


class Timer:
    def __init__(self, seconds: float, callback: object) -> None:
        self.cancelled = False

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True


def test_idle_release_changes_cancel_and_rearm_the_countdown() -> None:
    timers: list[Timer] = []

    def create_timer(seconds: float, callback: object) -> Timer:
        timer = Timer(seconds, callback)
        timers.append(timer)
        return timer

    service = Service(overlay=False)
    service._idle_release = mem.IdleRelease(lambda: None, 10, timer=create_timer)
    service._on_state("idle")
    server = Server(lambda **kwargs: service, [], io.StringIO(), settings=FakeSettings(wire.Settings()))
    server._service = service

    server._dispatch(wire.SettingsSet(wire.Changes(idle_release=False)))
    assert timers[0].cancelled

    server._dispatch(wire.SettingsSet(wire.Changes(idle_release=True)))
    assert len(timers) == 2
    assert not timers[1].cancelled


def test_enabling_idle_release_does_not_arm_it_during_a_command() -> None:
    timers: list[Timer] = []

    def create_timer(seconds: float, callback: object) -> Timer:
        timer = Timer(seconds, callback)
        timers.append(timer)
        return timer

    service = Service(overlay=False)
    service._idle_release = mem.IdleRelease(lambda: None, 0, timer=create_timer)
    service._on_state("thinking")
    server = Server(lambda **kwargs: service, [], io.StringIO(),
                    settings=FakeSettings(wire.Settings(idle_release=False)))
    server._service = service

    server._dispatch(wire.SettingsSet(wire.Changes(idle_release=True)))

    assert timers == []
