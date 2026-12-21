"""Changing the live-conversation setting restarts a listening service at once.

A fake service, in-memory streams and no model, microphone or screen: the settings change
stops and starts the running listener, a stopped service only keeps the value, and setting
the same backend again changes nothing (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import io
import json
import threading

import pytest

from runtime import wire
from runtime.realtime import codes
from runtime.server import Server
from tests.support.server_fakes import FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness


def start_listening(harness: Harness) -> None:
    harness.pipe.feed({"v": 1, "type": "start"})
    harness.records.wait_for(lambda r: isinstance(r, wire.State) and r.value == "idle")


def test_turning_the_conversation_on_restarts_a_listening_service():
    service = FakeService()
    store = FakeSettings(wire.Settings())
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "gemini"}})
        harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert service.restarts == 1
    assert store.settings.conversation == "gemini"


def test_ending_the_conversation_restarts_the_listening_service():
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="openai"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "off"}})
        harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert service.restarts == 1
    assert store.settings.conversation == "off"


def test_a_conversation_change_while_the_service_is_stopped_is_only_saved():
    service = FakeService()
    store = FakeSettings(wire.Settings())
    with Harness(factory_for(service), settings=store) as harness:
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "gemini"}})
        harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert service.restarts == 0
    assert store.settings.conversation == "gemini"


def test_setting_the_same_conversation_backend_again_restarts_nothing():
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "gemini"}})
        harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert service.restarts == 0


def test_a_settings_change_that_is_not_the_conversation_restarts_nothing():
    service = FakeService()
    store = FakeSettings(wire.Settings())
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"look": False}})
        harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert service.restarts == 0


def test_setting_acknowledgment_waits_until_the_old_listener_is_signaled() -> None:
    class BlockingService(FakeService):
        def __init__(self) -> None:
            super().__init__()
            self.entered = threading.Event()
            self.release = threading.Event()

        def restart(self) -> None:
            self.entered.set()
            self.release.wait(2)

    service = BlockingService()
    with Harness(factory_for(service)) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "gemini"}})
        assert service.entered.wait(2)
        try:
            assert not any(isinstance(record, wire.SettingsChanged) for record in harness.records.records())
        finally:
            service.release.set()
        harness.records.wait_for(lambda record: isinstance(record, wire.SettingsChanged))


@pytest.mark.parametrize("changes", [{"activation": "always"}, {"hold_key": "f5"}])
def test_activation_changes_restart_the_listening_service(changes: dict[str, str]) -> None:
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        start_listening(harness)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": changes})
        harness.records.wait_for(lambda record: isinstance(record, wire.SettingsChanged))

    assert service.restarts == 1


def test_a_conversation_start_failure_warns_and_keeps_the_saved_choice() -> None:
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert settings.read().conversation == "gemini"
    assert [record["type"] for record in records] == ["warning", "settings"]
    assert records[0]["message"] == "unavailable"
    assert records[1]["settings"]["conversation"] == "gemini"
    assert records[1]["settings"]["conversation_failed"] is True


def test_an_old_conversation_failure_does_not_disable_a_new_selection() -> None:
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="openai"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert settings.read().conversation == "openai"
    assert records == []


def test_a_conversation_warning_is_not_repeated_on_the_next_start() -> None:
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)
    server._service = FakeService()
    server._service.warnings.append("unavailable")

    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})
    server._flush_warnings()

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [record["type"] for record in records] == ["warning", "settings"]
    assert records[1]["settings"]["conversation_failed"] is True


def test_a_language_change_restarts_an_injected_listening_service() -> None:
    service = FakeService()
    settings = FakeSettings(wire.Settings(language="es"))
    output = io.StringIO()
    server = Server(lambda **kwargs: service, [], output, settings=settings)
    server._service = service
    service.is_running = True

    server._dispatch(wire.SettingsSet(wire.Changes(language="en")))

    assert settings.read().language == "en"
    assert service.restarts == 1
    assert json.loads(output.getvalue())["type"] == "settings"


def test_a_generic_warning_flushes_before_the_live_failure_code() -> None:
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)
    service = FakeService()
    service.warnings.extend(["the trained selector is not installed", codes.LIVE_AUTH])
    server._service = service

    server._on_event("conversation_failed", {"conversation": "gemini", "message": codes.LIVE_AUTH})
    server._on_event("warning", {"message": "the trained selector is not installed"})

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [record["type"] for record in records] == ["warning", "warning", "settings"]
    assert [record["message"] for record in records[:2]] == [
        "the trained selector is not installed",
        codes.LIVE_AUTH,
    ]
    assert records[2]["settings"]["conversation_failed"] is True
    assert settings.read().conversation == "gemini"
