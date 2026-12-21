"""Conversation failures keep the selected provider and report a transient flag for a retry.

Fakes only: a failed live conversation must not quietly turn the saved choice off, must
survive unrelated settings updates, and clears its flag on a retry or a successful start.
"""
from __future__ import annotations

import io
import json

import pytest

from runtime import wire
from runtime.server import Server
from tests.support.server_fakes import FakeService, FakeSettings, factory_for
from tests.support.server_harness import Harness


def start_listening(harness: Harness) -> None:
    harness.pipe.feed({"v": 1, "type": "start"})
    harness.records.wait_for(lambda record: isinstance(record, wire.State) and record.value == "idle")


def decode_records(output: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in output.getvalue().splitlines()]


def fail(service: FakeService, provider: str = "gemini") -> None:
    service.warnings.append("unavailable")
    service.emit("conversation_failed", {"conversation": provider, "message": "unavailable"})


def test_a_conversation_failure_keeps_the_selected_provider_without_retrying():
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        fail(service)
        warning = harness.records.wait_for(lambda record: isinstance(record, wire.Warning))
        answer = harness.records.wait_for(lambda record: isinstance(record, wire.SettingsChanged))

    assert warning.message == "unavailable"
    assert answer.settings.conversation == "gemini"
    assert answer.settings.conversation_failed is True
    assert store.settings.conversation == "gemini"
    assert service.restarts == 0


def test_an_unrelated_settings_change_keeps_the_failed_conversation_flag():
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        fail(service)
        harness.records.wait_for(lambda record: isinstance(record, wire.SettingsChanged))
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"look": False}})
        updated = harness.records.wait_for(
            lambda record: isinstance(record, wire.SettingsChanged) and record.settings.look is False)

    assert updated.settings.conversation == "gemini"
    assert updated.settings.conversation_failed is True


def test_setting_the_same_conversation_after_a_failure_restarts_and_clears_the_flag():
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        fail(service)
        harness.records.wait_for(
            lambda record: isinstance(record, wire.SettingsChanged) and record.settings.conversation_failed is True)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": "gemini"}})
        retried = harness.records.wait_for(
            lambda record: isinstance(record, wire.SettingsChanged) and record.settings.conversation_failed is None)

    assert retried.settings.conversation == "gemini"
    assert store.settings.conversation == "gemini"
    assert service.restarts == 1


@pytest.mark.parametrize("selected", ["off", "openai"])
def test_choosing_another_conversation_after_a_failure_clears_the_flag(selected: str):
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        fail(service)
        harness.records.wait_for(
            lambda record: isinstance(record, wire.SettingsChanged) and record.settings.conversation_failed is True)
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"conversation": selected}})
        changed = harness.records.wait_for(
            lambda record: isinstance(record, wire.SettingsChanged) and record.settings.conversation == selected)

    assert changed.settings.conversation_failed is None
    assert store.settings.conversation == selected


def test_a_successful_conversation_start_clears_the_failure_flag():
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)
    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})
    output.seek(0)
    output.truncate(0)

    server._on_event("conversation_started", {"conversation": "gemini"})

    records = decode_records(output)
    assert [record["type"] for record in records] == ["settings"]
    assert records[0]["settings"]["conversation"] == "gemini"
    assert "conversation_failed" not in records[0]["settings"]
    assert settings.read().conversation == "gemini"


def test_a_start_for_another_provider_does_not_clear_the_failure_flag():
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="openai"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)
    server._on_event("conversation_failed", {"conversation": "openai", "message": "unavailable"})
    output.seek(0)
    output.truncate(0)

    server._on_event("conversation_started", {"conversation": "gemini"})
    server._dispatch(wire.SettingsSet(wire.Changes(look=False)))

    records = decode_records(output)
    assert [record["type"] for record in records] == ["settings"]
    assert records[0]["settings"]["conversation_failed"] is True


def test_a_failure_for_a_previous_provider_does_not_mark_the_current_selection():
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="openai"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})
    server._dispatch(wire.SettingsSet(wire.Changes(look=False)))

    records = decode_records(output)
    assert [record["type"] for record in records] == ["warning", "settings"]
    assert settings.read().conversation == "openai"
    assert "conversation_failed" not in records[1]["settings"]


def test_a_failure_while_the_conversation_is_off_emits_no_settings():
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="off"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "off", "message": "unavailable"})

    records = decode_records(output)
    assert [record["type"] for record in records] == ["warning"]
    assert settings.read().conversation == "off"


def test_ready_reports_the_transient_failure_flag():
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings,
                    languages=("en",), accounts=wire.Accounts(False, False, False))
    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})
    output.seek(0)
    output.truncate(0)

    server._dispatch(wire.Hello("test", "0"))

    records = decode_records(output)
    assert records[0]["type"] == "ready"
    assert records[0]["settings"]["conversation_failed"] is True
