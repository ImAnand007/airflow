from __future__ import annotations

import threading
from types import SimpleNamespace

from runtime.service import Service


class FakeModel:
    def __init__(self) -> None:
        self.released = 0
        self.ensured = 0
        self.release_started = threading.Event()
        self.release_continue = threading.Event()
        self.ensure_started = threading.Event()
        self.ensure_continue = threading.Event()
        self.ensured_event = threading.Event()
        self.is_release_blocked = False
        self.is_ensure_blocked = False

    def release(self) -> bool:
        self.released += 1
        if self.is_release_blocked:
            self.release_started.set()
            self.release_continue.wait(5)
        return True

    def ensure(self) -> object:
        self.ensured += 1
        if self.is_ensure_blocked:
            self.ensure_started.set()
            self.ensure_continue.wait(5)
        self.ensured_event.set()
        return self


class InterruptibleService(Service):
    def __init__(self) -> None:
        super().__init__(overlay=False)
        self.backend = FakeModel()
        self.brain = FakeModel()
        self.brain.pre = FakeModel()
        self.models = [self.backend, self.brain, self.brain.pre]
        self.live = SimpleNamespace(session=SimpleNamespace(brain=self.brain))


def test_listening_during_a_release_does_not_block_or_release_the_other_models():
    service = InterruptibleService()
    first = service.models[0]
    first.is_release_blocked = True
    service._emit("state", {"value": "idle"})

    release_thread = threading.Thread(target=service._release_idle_models)
    release_thread.start()
    assert first.release_started.wait(5)

    listener_done = threading.Event()

    def listen() -> None:
        service._emit("state", {"value": "listening"})
        listener_done.set()

    listener_thread = threading.Thread(target=listen)
    listener_thread.start()
    assert listener_done.wait(5)

    assert [model.released for model in service.models] == [1, 0, 0]
    assert [model.ensured for model in service.models] == [0, 0, 0]

    first.release_continue.set()
    release_thread.join(5)
    listener_thread.join(5)
    assert not release_thread.is_alive() and not listener_thread.is_alive()

    for model in service.models:
        assert model.ensured_event.wait(5)
    assert [model.released for model in service.models] == [1, 0, 0]
    assert [model.ensured for model in service.models] == [1, 1, 1]


def test_a_release_in_progress_when_a_command_ends_is_ignored():
    service = InterruptibleService()
    first = service.models[0]
    first.is_release_blocked = True
    service._emit("state", {"value": "idle"})

    release_thread = threading.Thread(target=service._release_idle_models)
    release_thread.start()
    assert first.release_started.wait(5)

    service._emit("state", {"value": "thinking"})
    service._emit("state", {"value": "idle"})
    first.release_continue.set()
    release_thread.join(5)

    assert not release_thread.is_alive()
    assert [model.released for model in service.models] == [1, 0, 0]


def test_a_warm_started_before_idle_stops_before_the_next_model():
    service = InterruptibleService()
    first = service.models[0]
    first.is_ensure_blocked = True

    service._emit("state", {"value": "listening"})
    assert first.ensure_started.wait(5)
    service._emit("state", {"value": "idle"})

    release_thread = threading.Thread(target=service._release_idle_models)
    release_thread.start()
    first.ensure_continue.set()
    release_thread.join(5)

    assert not release_thread.is_alive()
    assert [model.ensured for model in service.models] == [1, 0, 0]
    assert [model.released for model in service.models] == [1, 1, 1]


def test_a_warm_requested_before_idle_is_ignored_after_the_release_finishes():
    service = InterruptibleService()
    first = service.models[0]
    first.is_release_blocked = True
    service._emit("state", {"value": "idle"})

    release_thread = threading.Thread(target=service._release_idle_models)
    release_thread.start()
    assert first.release_started.wait(5)

    service._emit("state", {"value": "listening"})
    service._emit("state", {"value": "idle"})
    first.release_continue.set()
    release_thread.join(5)

    service._emit("state", {"value": "listening"})
    for model in service.models:
        assert model.ensured_event.wait(5)
    assert [model.ensured for model in service.models] == [1, 1, 1]
    assert [model.released for model in service.models] == [1, 0, 0]


def test_a_close_during_a_release_stops_the_remaining_models():
    service = InterruptibleService()
    first = service.models[0]
    first.is_release_blocked = True
    service._emit("state", {"value": "idle"})

    release_thread = threading.Thread(target=service._release_idle_models)
    release_thread.start()
    assert first.release_started.wait(5)

    service.close()
    first.release_continue.set()
    release_thread.join(5)

    assert not release_thread.is_alive()
    assert [model.released for model in service.models] == [1, 0, 0]
