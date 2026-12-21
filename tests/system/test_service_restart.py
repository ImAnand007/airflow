"""Restarting the listener so a changed live-conversation setting takes effect at once.

Fakes only: the listener waits on the halt flag, so no model, microphone or Mac is touched
(AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import threading

from runtime.safety import StopFlag
from runtime.service import Service


class Recording(Service):
    """A service whose listener counts its launches and runs until it is told to stop."""

    def __init__(self, stop_on_retire: bool = False) -> None:
        super().__init__(overlay=False)
        self.launches = 0
        self.stop_on_retire = stop_on_retire
        self.launched = threading.Event()
        self.relaunched = threading.Event()
        self.retired = threading.Event()

    def _listen(self, source, once) -> None:
        self.launches += 1
        self.launched.set()
        if self.launches > 1:
            self.relaunched.set()
        self._halt.wait(5)
        if self.stop_on_retire:
            self.stop_flag.set()
        self.retired.set()


class Stubborn(Service):
    """A service whose listener stays alive past the halt, the way a build still loading does."""

    def __init__(self) -> None:
        super().__init__(overlay=False)
        self.launches = 0
        self.launched = threading.Event()
        self.finish = threading.Event()

    def _listen(self, source, once) -> None:
        self.launches += 1
        self.launched.set()
        self.finish.wait(15)


class FakePlayer:
    def __init__(self) -> None:
        self.stopped = 0

    def stop(self) -> None:
        self.stopped += 1


def start(service: Service) -> None:
    service.stop_flag = StopFlag()
    service.start()
    assert service.launched.wait(2)


def test_restart_replaces_the_listener():
    service = Recording()
    start(service)
    service.restart()

    assert service.relaunched.wait(2)
    assert service.running
    assert service.launches == 2
    service.stop()


def test_restart_does_nothing_while_the_service_is_stopped():
    service = Recording()

    service.restart()

    assert not service.running
    assert service.launches == 0


def test_restart_does_nothing_while_a_stop_is_already_on_its_way():
    service = Stubborn()
    start(service)
    first = service._thread
    service._halt.set()

    service.restart()

    assert service._thread is first and service.launches == 1
    service.finish.set()
    service.stop()


def test_a_stop_that_arrives_while_the_listener_retires_keeps_the_service_stopped():
    service = Recording(stop_on_retire=True)
    start(service)

    service.restart()

    assert service.retired.wait(2)
    service._thread.join(2)
    assert not service.running
    assert service.stop_flag.is_set()
    assert service.launches == 1


def test_restart_silences_the_running_conversation_at_once():
    service = Recording()
    service.audio_out = FakePlayer()
    start(service)
    player = service.audio_out

    service.restart()

    assert player.stopped == 1
    service.stop()


class ObservesRetirement(Recording):
    def __init__(self) -> None:
        super().__init__()
        self.command_stop_at_retirement = None

    def _listen(self, source, once) -> None:
        self.launches += 1
        self.launched.set()
        if self.launches > 1:
            self.relaunched.set()
        self._halt.wait(5)
        self.command_stop_at_retirement = self.stop_flag.is_set()
        self.retired.set()


def test_switch_does_not_use_the_clearable_command_stop_to_retire_the_listener() -> None:
    service = ObservesRetirement()
    start(service)

    service.restart()

    assert service.retired.wait(2)
    assert service.command_stop_at_retirement is False
    service.stop()


def test_replacement_starts_after_a_listener_outlives_the_join_timeout() -> None:
    service = Stubborn()
    start(service)
    restart = threading.Thread(target=service.restart)

    restart.start()
    restart.join(4)
    assert not restart.is_alive()
    service.launched.clear()
    assert not service.launched.wait(3.2)
    service.finish.set()

    assert service.launched.wait(2)
    assert service.launches == 2
    service.stop()


class RevisionRace(StopFlag):
    def __init__(self) -> None:
        super().__init__()
        self.reads = 0
        self.checked = threading.Event()
        self.resume = threading.Event()

    def revision(self) -> int:
        revision = super().revision()
        self.reads += 1
        if self.reads == 2:
            self.checked.set()
            self.resume.wait(2)
        return revision


def test_stop_after_restart_check_is_not_cleared_by_the_replacement() -> None:
    service = Recording()
    service.stop_flag = RevisionRace()
    service.start()
    assert service.launched.wait(2)
    restart = threading.Thread(target=service.restart)

    restart.start()
    assert service.stop_flag.checked.wait(2)
    service.stop_flag.set()
    service.stop_flag.resume.set()
    restart.join(2)

    assert service.stop_flag.is_set()
    assert service.launches == 1
    service.stop()


class Building(Stubborn):
    def _listen(self, source, once) -> None:
        self.launches += 1
        self.launched.set()
        if self.launches == 1:
            self.finish.wait(5)
            self.stop_flag = StopFlag()
        else:
            self._halt.wait(5)


def test_a_setting_changed_during_build_restarts_after_the_build_finishes() -> None:
    service = Building()
    service.start()
    assert service.launched.wait(2)

    try:
        service.restart()
        service.launched.clear()
        service.finish.set()
        assert service.launched.wait(2)
        assert service.launches == 2
    finally:
        service.finish.set()
        service.stop()


class ObservingStop(StopFlag):
    def __init__(self) -> None:
        super().__init__()
        self.signaled = threading.Event()

    def set(self) -> None:
        super().set()
        self.signaled.set()


def test_stop_signals_the_listener_even_when_the_service_lock_is_busy() -> None:
    service = Recording()
    service.stop_flag = ObservingStop()
    service.start()
    assert service.launched.wait(2)
    stopping = threading.Thread(target=service.stop)

    with service._lock:
        stopping.start()
        signaled = service.stop_flag.signaled.wait(0.5)

    stopping.join(2)
    assert signaled
    assert not service.running


class ClearedStopRace(StopFlag):
    def __init__(self) -> None:
        super().__init__()
        self.armed = False
        self.checked = threading.Event()
        self.resume = threading.Event()

    def is_set(self) -> bool:
        stopped = super().is_set()
        if self.armed:
            self.armed = False
            self.checked.set()
            self.resume.wait(2)
        return stopped


def test_a_stop_cleared_during_the_initial_restart_check_still_wins() -> None:
    service = Recording()
    service.stop_flag = ClearedStopRace()
    service.start()
    assert service.launched.wait(2)
    service.stop_flag.armed = True
    restart = threading.Thread(target=service.restart)

    try:
        restart.start()
        assert service.stop_flag.checked.wait(2)
        service.stop_flag.set()
        service.stop_flag.clear()
        service.stop_flag.resume.set()
        restart.join(2)
        service._thread.join(2)
        assert service.launches == 1
    finally:
        service.stop_flag.resume.set()
        service.stop()
