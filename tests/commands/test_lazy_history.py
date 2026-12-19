from __future__ import annotations

import io
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import server as server_module
from runtime import wire
from runtime.historyclear import HISTORY_BUSY_MESSAGE
from tests.support.server_fakes import FakeLive, FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness, say


class RecordingLive(FakeLive):
    def __init__(self, service: FakeService) -> None:
        super().__init__(service)
        self.clear_calls = 0

    def clear_history(self) -> int:
        self.clear_calls += 1
        return 5


class ClearAwareService(FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.live = RecordingLive(self)


class BlockingSayService(ClearAwareService):
    def __init__(self) -> None:
        super().__init__()
        self.first_started = threading.Event()
        self.release_first = threading.Event()

    def on_finish(self, service: FakeService, text: str, lang: str) -> SimpleNamespace:
        if text == "first":
            self.first_started.set()
            assert self.release_first.wait(2.0)
        return SimpleNamespace(transcript=text, lang=lang)


class BlockingBuildService(ClearAwareService):
    def __init__(self) -> None:
        super().__init__()
        self.build_started = threading.Event()
        self.release_build = threading.Event()

    def build(self) -> None:
        self.build_started.set()
        assert self.release_build.wait(2.0)
        super().build()


def server_for(service: FakeService, writer: io.StringIO) -> server_module.Server:
    server = server_module.Server(factory_for(service), [], writer, settings=FakeSettings(wire.Settings()))
    server._ensure_service()
    return server


def decoded_records(writer: io.StringIO) -> list[object]:
    return [wire.decode(line) for line in writer.getvalue().splitlines() if line]


def test_history_clear_is_refused_while_a_typed_say_is_waiting() -> None:
    service = BlockingSayService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert service.first_started.wait(2.0)
        harness.pipe.feed(say("second"))
        harness.pipe.feed({"v": 1, "type": "history_clear"})

        error = harness.records.wait_for(lambda record: isinstance(record, wire.Error))

        assert error == wire.Error(HISTORY_BUSY_MESSAGE, False)
        assert error.fatal is False
        assert service.live.clear_calls == 0
        service.release_first.set()
        assert service.live.finished.wait(2.0)

    assert service.live.clear_calls == 0


def test_history_clear_is_refused_after_a_typed_say_is_popped_before_owning() -> None:
    service = BlockingBuildService()
    with Harness(factory_for(service), detect_language=lambda _: "en") as harness:
        harness.pipe.feed(say("first"))
        assert service.build_started.wait(2.0)
        assert harness.server._say_jobs.empty()
        harness.pipe.feed({"v": 1, "type": "history_clear"})

        error = harness.records.wait_for(lambda record: isinstance(record, wire.Error))

        assert error == wire.Error(HISTORY_BUSY_MESSAGE, False)
        assert error.fatal is False
        assert service.live.clear_calls == 0
        service.release_build.set()
        assert service.live.finished.wait(2.0)

    assert service.live.clear_calls == 0


def test_history_clear_is_refused_while_the_live_is_loading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    monkeypatch.setenv("FREEFALL_LOGS", str(tmp_path / "logs"))
    service = FakeService()
    service.live = None
    writer = io.StringIO()
    server = server_for(service, writer)

    server._handle(wire.encode(wire.HistoryClear()))

    assert decoded_records(writer) == [wire.Error(HISTORY_BUSY_MESSAGE, False)]


def test_history_clear_still_clears_a_ready_idle_live_before_listening_starts() -> None:
    service = ClearAwareService()
    writer = io.StringIO()
    server = server_for(service, writer)

    server._handle(wire.encode(wire.HistoryClear()))

    assert service.live.clear_calls == 1
    assert decoded_records(writer) == [wire.HistoryCleared(5)]
