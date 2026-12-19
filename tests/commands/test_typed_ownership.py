from __future__ import annotations

import io
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import server as server_module
from runtime import wire
from runtime.command_owner import CommandOwner
from tests.support.server_fakes import FakeService, FakeSettings, factory_for


class RecordingOwner:
    def __init__(self) -> None:
        self._owner = CommandOwner()
        self.acquired: list[object] = []
        self.released: list[object] = []
        self.before_acquire: Callable[[], None] | None = None

    def is_free(self) -> bool:
        probe = object()
        if not self._owner.try_acquire(probe):
            return False
        self._owner.release(probe)
        return True

    def try_acquire(self, token: object) -> bool:
        if self.before_acquire is not None:
            self.before_acquire()
        if not self._owner.try_acquire(token):
            return False
        self.acquired.append(token)
        return True

    def release(self, token: object) -> None:
        self.released.append(token)
        self._owner.release(token)


class ObservingFlag:
    def __init__(self, owner: RecordingOwner, initially_set: bool = False) -> None:
        self._owner = owner
        self._is_set = initially_set
        self.clears = 0
        self.clear_while_free: list[bool] = []

    def set(self) -> None:
        self._is_set = True

    def clear(self) -> None:
        self.clears += 1
        self.clear_while_free.append(self._owner.is_free())
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set


class OwnedLive:
    def __init__(self, owner: RecordingOwner | None = None) -> None:
        self.command_owner = owner if owner is not None else RecordingOwner()
        self.deliberate = False
        self.last_site: str | None = "old"
        self.events: list[str] = []
        self.free_at: dict[str, bool] = {}
        self.cancels = 0
        self.finished: list[tuple[str, str]] = []
        self.start_error: Exception | None = None
        self.finish_error: Exception | None = None
        self.cancel_error: Exception | None = None

    def start(self) -> None:
        self.events.append("start")
        self.free_at["start"] = self.command_owner.is_free()
        if self.start_error is not None:
            raise self.start_error

    def speech_started(self) -> None:
        self.events.append("speech_started")
        self.free_at["speech_started"] = self.command_owner.is_free()

    def finish(self, text: str, lang: str) -> SimpleNamespace:
        self.events.append("finish")
        self.free_at["finish"] = self.command_owner.is_free()
        if self.finish_error is not None:
            raise self.finish_error
        self.finished.append((text, lang))
        return SimpleNamespace(transcript=text, lang=lang)

    def cancel(self) -> None:
        self.events.append("cancel")
        self.free_at["cancel"] = self.command_owner.is_free()
        self.cancels += 1
        if self.cancel_error is not None:
            raise self.cancel_error


class OwnedService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.live = OwnedLive()


class FalseyService(FakeService):
    def __bool__(self) -> bool:
        return False


def server_for(service: FakeService) -> tuple[server_module.Server, io.StringIO]:
    writer = io.StringIO()
    server = server_module.Server(factory_for(service), [], writer, settings=FakeSettings(wire.Settings()))
    return server, writer


def records(writer: io.StringIO) -> list[object]:
    return [wire.decode(line) for line in writer.getvalue().splitlines() if line]


def test_a_typed_command_owns_the_live_from_before_start_until_after_finish() -> None:
    service = OwnedService()
    live = service.live
    service.stop_flag.set()
    server, writer = server_for(service)

    server._run_command("abrí notas", "es")

    assert live.events == ["start", "speech_started", "finish"]
    assert live.free_at == {"start": False, "speech_started": False, "finish": False}
    assert live.deliberate is True and live.last_site is None
    assert not service.stop_flag.is_set()
    assert live.command_owner.is_free()
    assert records(writer) == [wire.Transcript("abrí notas", "es", True)]


def test_a_typed_command_acquires_before_mutating_live_or_clearing_the_stop_flag() -> None:
    service = OwnedService()
    live = service.live
    flag = ObservingFlag(live.command_owner, initially_set=True)
    service.stop_flag = flag
    observed: list[tuple[bool, bool]] = []

    def snapshot() -> None:
        observed.append((live.deliberate, flag.is_set()))

    live.command_owner.before_acquire = snapshot
    server, _writer = server_for(service)

    server._run_command("abrí notas", "es")

    assert observed == [(False, True)]
    assert flag.clears == 1 and flag.clear_while_free == [False]
    assert live.deliberate is True


def test_a_typed_command_rejected_while_voice_owns_the_live_leaves_voice_untouched() -> None:
    service = OwnedService()
    live = service.live
    voice_token = object()
    assert live.command_owner.try_acquire(voice_token)
    flag = ObservingFlag(live.command_owner, initially_set=True)
    service.stop_flag = flag
    server, writer = server_for(service)

    server._run_command("abrí notas", "es")
    server._run_command("abrí otra cosa", "es")

    errors = records(writer)
    assert errors == [wire.Error("another command is already running", False)] * 2
    assert errors[0].fatal is False
    assert live.deliberate is False
    assert live.events == [] and live.finished == []
    assert flag.is_set() and flag.clears == 0
    assert not live.command_owner.is_free()

    live.command_owner.release(voice_token)

    assert live.command_owner.is_free()


def test_each_typed_command_acquires_a_unique_token_and_releases_it() -> None:
    service = OwnedService()
    live = service.live
    server, _writer = server_for(service)

    server._run_command("primero", "es")
    server._run_command("segundo", "es")

    assert len(live.command_owner.acquired) == 2
    assert live.command_owner.acquired[0] is not live.command_owner.acquired[1]
    assert live.command_owner.released == live.command_owner.acquired
    assert live.command_owner.is_free()


def test_a_stale_typed_command_releases_ownership_without_canceling_the_live() -> None:
    service = OwnedService()
    live = service.live
    flag = ObservingFlag(live.command_owner, initially_set=True)
    service.stop_flag = flag
    server, writer = server_for(service)
    live.command_owner.before_acquire = server._cancel

    server._run_command("abrí notas", "es")

    assert live.events == [] and live.cancels == 0
    assert flag.is_set() and flag.clears == 0
    assert live.command_owner.released == live.command_owner.acquired
    assert live.command_owner.is_free()
    assert records(writer) == []


@pytest.mark.parametrize("failure_field", ["start_error", "finish_error"])
def test_a_failed_typed_command_cancels_while_owned_and_releases_ownership(failure_field: str) -> None:
    service = OwnedService()
    live = service.live
    setattr(live, failure_field, RuntimeError("failed"))
    server, writer = server_for(service)

    with pytest.raises(RuntimeError, match="failed"):
        server._run_command("abrí notas", "es")

    assert live.cancels == 1
    assert live.free_at["cancel"] is False
    assert live.command_owner.is_free()
    assert records(writer) == []


def test_a_cancel_failure_does_not_mask_the_original_failure_and_still_releases_ownership() -> None:
    service = OwnedService()
    live = service.live
    live.finish_error = RuntimeError("finish failed")
    live.cancel_error = RuntimeError("cancel failed")
    server, _writer = server_for(service)

    with pytest.raises(RuntimeError, match="finish failed"):
        server._run_command("abrí notas", "es")

    assert live.cancels == 1 and live.free_at["cancel"] is False
    assert live.command_owner.is_free()


def test_a_live_without_command_owner_still_runs_typed_commands() -> None:
    service = FakeService()
    assert not hasattr(service.live, "command_owner")
    server, writer = server_for(service)

    server._run_command("abrí notas", "es")

    assert service.built is True
    assert service.live.deliberate is True
    assert service.live.finished.is_set()
    assert wire.Transcript("abrí notas", "es", True) in records(writer)


def test_a_live_without_command_owner_propagates_a_finish_failure() -> None:
    service = FakeService()

    def fail(_service: FakeService, text: str, lang: str) -> SimpleNamespace:
        raise RuntimeError("finish failed")

    service.on_finish = fail
    server, _writer = server_for(service)

    with pytest.raises(RuntimeError, match="finish failed"):
        server._run_command("abrí notas", "es")


def test_a_falsey_service_is_not_rebuilt_by_the_factory() -> None:
    service = FalseyService()
    created: list[FakeService] = []

    def factory(**kwargs: object) -> FakeService:
        created.append(service)
        service.configure(**kwargs)
        return service

    server = server_module.Server(factory, [], io.StringIO(), settings=FakeSettings(wire.Settings()))

    server._ensure_service()
    server._ensure_service()

    assert created == [service]
    assert server._service is service
