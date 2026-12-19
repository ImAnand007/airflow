from __future__ import annotations

import io

import pytest

from runtime import server as server_module
from runtime import wire
from runtime.typed_command import CANCEL_FAILURE_MESSAGE
from tests.support.server_fakes import FakeSettings, factory_for
from tests.commands.test_typed_ownership import ObservingFlag, OwnedService


def server_with_errors(service: OwnedService) -> tuple[server_module.Server, io.StringIO, io.StringIO]:
    records = io.StringIO()
    errors = io.StringIO()
    server = server_module.Server(factory_for(service), [], records, error_writer=errors,
                                  settings=FakeSettings(wire.Settings()))
    return server, records, errors


def test_a_cancel_failure_logs_only_its_category_and_keeps_the_original_exception() -> None:
    service = OwnedService()
    live = service.live
    live.finish_error = RuntimeError("finish failed secret")
    live.cancel_error = RuntimeError("cancel failed hunter2")
    server, records_writer, errors = server_with_errors(service)

    with pytest.raises(RuntimeError, match="finish failed secret"):
        server._run_command("abrí notas", "es")

    assert errors.getvalue() == f"{CANCEL_FAILURE_MESSAGE}: RuntimeError\n"
    assert "hunter2" not in errors.getvalue() and "finish failed" not in errors.getvalue()
    assert live.free_at["cancel"] is False
    assert live.command_owner.is_free()
    assert records_writer.getvalue() == ""


def test_a_start_failure_keeps_itself_when_cancel_cleanup_fails() -> None:
    service = OwnedService()
    live = service.live
    live.start_error = RuntimeError("start failed")
    live.cancel_error = ValueError("cancel failed hunter2")
    server, _records, errors = server_with_errors(service)

    with pytest.raises(RuntimeError, match="start failed"):
        server._run_command("abrí notas", "es")

    assert errors.getvalue() == f"{CANCEL_FAILURE_MESSAGE}: ValueError\n"
    assert live.cancels == 1 and live.free_at["cancel"] is False
    assert live.command_owner.is_free()


def test_a_successful_typed_command_logs_no_cleanup_failure() -> None:
    service = OwnedService()
    server, records_writer, errors = server_with_errors(service)

    server._run_command("abrí notas", "es")

    assert errors.getvalue() == ""
    assert service.live.finished == [("abrí notas", "es")]
    assert service.live.command_owner.is_free()
    sent = [wire.decode(line) for line in records_writer.getvalue().splitlines() if line]
    assert sent == [wire.Transcript("abrí notas", "es", True)]


def test_a_cancel_failure_after_an_interrupt_keeps_the_interrupt() -> None:
    service = OwnedService()
    live = service.live
    live.finish_error = KeyboardInterrupt("stop")
    live.cancel_error = RuntimeError("cancel failed")
    server, _records, errors = server_with_errors(service)

    with pytest.raises(KeyboardInterrupt):
        server._run_command("abrí notas", "es")

    assert errors.getvalue() == f"{CANCEL_FAILURE_MESSAGE}: RuntimeError\n"
    assert live.command_owner.is_free()


def test_a_stale_typed_command_never_cancels_or_logs_cleanup() -> None:
    service = OwnedService()
    live = service.live
    flag = ObservingFlag(live.command_owner, initially_set=True)
    service.stop_flag = flag
    live.cancel_error = RuntimeError("cancel failed")
    server, records_writer, errors = server_with_errors(service)
    live.command_owner.before_acquire = server._cancel

    server._run_command("abrí notas", "es")

    assert live.cancels == 0 and live.events == []
    assert flag.is_set() and flag.clears == 0
    assert errors.getvalue() == "" and records_writer.getvalue() == ""
    assert live.command_owner.is_free()


class UnloggableServer(server_module.Server):
    def _log(self, message: str) -> None:
        raise RuntimeError("log failed")


def test_a_cleanup_log_failure_does_not_mask_the_original_exception() -> None:
    service = OwnedService()
    live = service.live
    live.finish_error = RuntimeError("finish failed")
    live.cancel_error = RuntimeError("cancel failed")
    server = UnloggableServer(factory_for(service), [], io.StringIO(),
                              settings=FakeSettings(wire.Settings()))

    with pytest.raises(RuntimeError, match="finish failed"):
        server._run_command("abrí notas", "es")

    assert live.command_owner.is_free()
