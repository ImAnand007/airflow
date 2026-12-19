from __future__ import annotations

import io
import threading
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime.server import Server


class FixedSettings:
    def __init__(self, language: str = "en") -> None:
        self.language = language

    def read(self) -> SimpleNamespace:
        return SimpleNamespace(language=self.language)


def make_server(service_factory: Callable[..., object]) -> Server:
    return Server(service_factory, [], io.StringIO(), settings=FixedSettings())


def test_concurrent_service_creation_constructs_one_service() -> None:
    creation_started = threading.Event()
    release_creation = threading.Event()
    created: list[object] = []

    def create_service(**kwargs: object) -> object:
        creation_started.set()
        assert release_creation.wait(2)
        service = object()
        created.append(service)
        return service

    server = make_server(create_service)
    results: list[object] = []

    def ensure_service() -> None:
        server._ensure_service()
        results.append(server._service)

    first = threading.Thread(target=ensure_service, daemon=True)
    first.start()
    assert creation_started.wait(2)

    second_started = threading.Event()

    def ensure_service_second() -> None:
        second_started.set()
        ensure_service()

    second = threading.Thread(target=ensure_service_second, daemon=True)
    second.start()
    assert second_started.wait(2)
    second.join(0.15)
    assert second.is_alive()

    release_creation.set()
    first.join(2)
    second.join(2)

    assert len(created) == 1
    assert results == [created[0], created[0]]


def test_service_creation_retries_after_the_factory_fails() -> None:
    attempts = 0
    service = object()

    def create_service(**kwargs: object) -> object:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("first attempt failed")
        return service

    server = make_server(create_service)
    with pytest.raises(RuntimeError, match="first attempt failed"):
        server._ensure_service()
    assert not server._service_lock.locked()
    assert server._service is None

    server._ensure_service()

    assert server._service is service
    assert attempts == 2
    assert not server._service_lock.locked()
