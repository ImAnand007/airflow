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

    def _listen(self, source, once) -> None:
        self.launches += 1
        self.launched.set()
        self._halt.wait(5)
        if self.stop_on_retire:
            self.stop_flag.set()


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
        self.finish.wait(5)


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
    first = service._thread

    service.restart()

    assert service.running and service._thread is not first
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
