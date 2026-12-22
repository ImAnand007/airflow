from __future__ import annotations

import threading
from collections.abc import Iterator
from types import SimpleNamespace

import numpy as np

from runtime.activation import Settings
from runtime.command_owner import CommandOwner
from runtime.service import Service
from runtime.stopflag import StopFlag

SILENCE = np.zeros(160, dtype=np.float32)


class Silence:
    """A microphone that hears nothing until its listener is closed."""

    def __enter__(self) -> Silence:
        return self

    def __exit__(self, *exception: object) -> None:
        return None

    def __iter__(self) -> Iterator[np.ndarray]:
        while True:
            threading.Event().wait(0.01)
            yield SILENCE


class CommandLoop(Service):
    """A service in its command loop, with no model, no key and no real microphone."""

    def __init__(self) -> None:
        super().__init__(overlay=False, dry_run=True, activation=Settings(mode="always"))
        self.stop_flag = StopFlag()
        self.default_lang = "es"
        self.backend = None
        self.live = SimpleNamespace(command_owner=CommandOwner(), deliberate=False,
                                    ex=SimpleNamespace(stop=self.stop_flag))
        self.opened = threading.Semaphore(0)

    def build(self) -> None:
        return None

    def _microphone(self, activation: object) -> Silence:
        self.opened.release()
        return Silence()


def test_a_setting_changed_after_a_stopped_command_still_replaces_the_listener() -> None:
    service = CommandLoop()
    service.start()
    assert service.opened.acquire(timeout=2)

    try:
        service.stop_flag.set()
        service.restart()

        assert service.opened.acquire(timeout=2)
        assert service.running and not service.stop_flag.is_set()
    finally:
        service.stop()


def test_the_replacement_waits_for_the_stopped_command_before_clearing_its_stop() -> None:
    service = CommandLoop()
    typed_command = object()
    service.start()
    assert service.opened.acquire(timeout=2)
    assert service.live.command_owner.try_acquire(typed_command)

    try:
        service.stop_flag.set()
        service.restart()

        assert not service.opened.acquire(timeout=0.3)
        assert service.stop_flag.is_set()

        service.live.command_owner.release(typed_command)
        assert service.opened.acquire(timeout=2)
    finally:
        service.stop()


def test_a_stop_ends_a_restart_that_waits_for_a_stopped_command() -> None:
    service = CommandLoop()
    service.start()
    assert service.opened.acquire(timeout=2)
    assert service.live.command_owner.try_acquire(object())
    service.stop_flag.set()
    service.restart()

    service.stop()

    assert not service.running
    assert service.stop_flag.is_set()
    assert not service.opened.acquire(blocking=False)
