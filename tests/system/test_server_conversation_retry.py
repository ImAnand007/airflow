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
    """Start the listener and wait for it to report idle."""
    harness.pipe.feed({"v": 1, "type": "start"})
    harness.records.wait_for(lambda record: isinstance(record, wire.State) and record.value == "idle")


def decode_records(output: io.StringIO) -> list[dict]:
    """Decode every record the server wrote to the output."""
    return [json.loads(line) for line in output.getvalue().splitlines()]


def fail(service: FakeService, provider: str = "gemini") -> None:
    """Emit a failed conversation event through the fake service."""
    service.warnings.append("unavailable")
    service.emit("conversation_failed", {"conversation": provider, "message": "unavailable"})


def test_a_conversation_failure_keeps_the_selected_provider_without_retrying() -> None:
    """A selected provider failure is flagged without changing the saved choice."""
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


def test_an_unrelated_settings_change_keeps_the_failed_conversation_flag() -> None:
    """Changing another setting preserves the failure flag for the selected provider."""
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


def test_setting_the_same_conversation_after_a_failure_restarts_and_clears_the_flag() -> None:
    """Selecting the failed provider again retries it and clears the flag."""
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
def test_choosing_another_conversation_after_a_failure_clears_the_flag(selected: str) -> None:
    """Choosing another provider or off clears the failure flag."""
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


def test_a_successful_conversation_start_clears_the_failure_flag() -> None:
    """A started event for the selected provider clears its failure flag."""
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


def test_a_start_for_another_provider_does_not_clear_the_failure_flag() -> None:
    """A started event for another provider leaves the selected failure flagged."""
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


def test_a_failure_for_a_previous_provider_is_ignored() -> None:
    """A stale failure for a provider that is not selected sends nothing."""
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="openai"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "gemini", "message": "unavailable"})
    server._dispatch(wire.SettingsSet(wire.Changes(look=False)))

    records = decode_records(output)
    assert settings.read().conversation == "openai"
    assert [record["type"] for record in records] == ["settings"]
    assert "conversation_failed" not in records[0]["settings"]


def test_a_stale_failure_warning_is_skipped_without_dropping_unrelated_warnings() -> None:
    """A stale failure code is never sent and unrelated warnings are delivered once."""
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="openai"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        service.warnings.append(codes.LIVE_KEY)
        service.warnings.append("the trained selector is not installed")
        service.emit("warning", {"message": "the trained selector is not installed"})
        warning = harness.records.wait_for(lambda record: isinstance(record, wire.Warning))
        service.emit("conversation_failed", {"conversation": "gemini", "message": codes.LIVE_KEY})
        service.emit("warning", {"message": "the trained selector is not installed"})

    warnings = [record for record in harness.records.records() if isinstance(record, wire.Warning)]
    assert warning.message == "the trained selector is not installed"
    assert [record.message for record in warnings] == ["the trained selector is not installed"]
    assert service.warnings == [codes.LIVE_KEY, "the trained selector is not installed"]
    assert not any(isinstance(record, wire.SettingsChanged) and record.settings.conversation_failed
                   for record in harness.records.records())


def test_a_selected_failure_code_is_delivered_once_after_a_generic_flush() -> None:
    """A flush before a matching failure skips its code, which the event then delivers once."""
    service = FakeService()
    store = FakeSettings(wire.Settings(conversation="gemini"))
    with Harness(factory_for(service), settings=store) as harness:
        start_listening(harness)
        service.warnings.append(codes.LIVE_KEY)
        service.warnings.append("the trained selector is not installed")
        service.emit("warning", {"message": "the trained selector is not installed"})
        harness.records.wait_for(lambda record: isinstance(record, wire.Warning))
        service.emit("conversation_failed", {"conversation": "gemini", "message": codes.LIVE_KEY})
        service.emit("warning", {"message": "the trained selector is not installed"})

    warnings = [record.message for record in harness.records.records() if isinstance(record, wire.Warning)]
    assert warnings == ["the trained selector is not installed", codes.LIVE_KEY]
    assert any(isinstance(record, wire.SettingsChanged) and record.settings.conversation_failed
               for record in harness.records.records())


def test_a_failure_while_the_conversation_is_off_is_ignored() -> None:
    """A failure while the conversation is off emits no warning or settings."""
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="off"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": "off", "message": "unavailable"})

    assert decode_records(output) == []
    assert settings.read().conversation == "off"


def test_malformed_conversation_events_are_ignored() -> None:
    """Conversation events with non-string fields are ignored safely."""
    output = io.StringIO()
    settings = FakeSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings)

    server._on_event("conversation_failed", {"conversation": ["gemini"], "message": None})
    server._on_event("conversation_started", {"conversation": 1})

    assert decode_records(output) == []
    assert settings.read().conversation == "gemini"


def test_ready_reports_the_transient_failure_flag() -> None:
    """Ready includes the failure flag for the selected failed provider."""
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


def test_ready_holds_the_settings_lock_while_it_reads() -> None:
    """Ready keeps other threads out of the settings lock until its read finishes."""
    output = io.StringIO()
    reading = threading.Event()
    release = threading.Event()

    class BlockingSettings(FakeSettings):
        def read(self) -> wire.Settings:
            """Wait until released, then return the stored settings."""
            reading.set()
            release.wait(2.0)
            return super().read()

    settings = BlockingSettings(wire.Settings(conversation="gemini"))
    server = Server(lambda **kwargs: None, [], output, settings=settings,
                    languages=("en",), accounts=wire.Accounts(False, False, False))
    reader = threading.Thread(target=lambda: server._dispatch(wire.Hello("test", "0")))
    reader.start()
    assert reading.wait(1.0)
    acquired = threading.Event()

    def try_lock() -> None:
        with server._settings_lock:
            acquired.set()

    probe = threading.Thread(target=try_lock)
    probe.start()
    assert not acquired.wait(0.05)
    release.set()
    assert acquired.wait(1.0)
    reader.join(1.0)
    probe.join(1.0)

    records = decode_records(output)
    assert records[0]["type"] == "ready"
    assert not reader.is_alive()


def test_ready_releases_the_settings_lock_before_collecting_accounts() -> None:
    """Ready calls the accounts source without holding the settings lock."""
    output = io.StringIO()
    acquired = threading.Event()
    server: Server

    def accounts_source() -> wire.Accounts:
        def acquire() -> None:
            with server._settings_lock:
                acquired.set()

        thread = threading.Thread(target=acquire)
        thread.start()
        assert acquired.wait(0.5)
        return wire.Accounts(False, False, False)

    server = Server(lambda **kwargs: None, [], output,
                    settings=FakeSettings(wire.Settings(conversation="gemini")),
                    languages=("en",), accounts_source=accounts_source)

    server._dispatch(wire.Hello("test", "0"))

    assert decode_records(output)[0]["type"] == "ready"
