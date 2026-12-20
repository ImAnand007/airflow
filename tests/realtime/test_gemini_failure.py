from __future__ import annotations

import base64
import json

import pytest

from runtime.realtime.enums import EventKind
from runtime.realtime.gemini import GeminiLive
from runtime.realtime.schema import RealtimeError
from tests.realtime.test_gemini_fakes import (
    MODEL, FakeConnector, frame, kinds, make_setup, open_backend,
)


@pytest.mark.parametrize("incoming", [
    "not json",
    "[]",
    json.dumps({"salutation": "hi"}),
    "{" + "x" * 70_000 + "}",
    frame("output.audio.append", data="not base64!"),
    frame("function_call", name="act", arguments={}),
    frame("function_call", call_id="x" * 129, name="act", arguments={}),
])
def test_malformed_frames_fail_closed_without_crashing(incoming: str):
    live = open_backend(FakeConnector([incoming]))

    assert kinds(live.poll(0.5)) == [EventKind.FAILED]
    assert live.poll(0.0) == []


@pytest.mark.parametrize("terminal, expected", [
    (frame("interaction.completed"), EventKind.CLOSED),
    (frame("interaction.cancelled"), EventKind.CLOSED),
    (frame("interaction.status_update", status="completed"), EventKind.CLOSED),
    (frame("interaction.status_update", status="cancelled"), EventKind.CLOSED),
    (frame("interaction.status_update", status="failed"), EventKind.FAILED),
    (frame("error"), EventKind.FAILED),
    (frame("interaction.requires_reconnection"), EventKind.FAILED),
])
def test_terminal_events_are_reported_once(terminal: str, expected: EventKind):
    live = open_backend(FakeConnector([terminal, frame("usage_update")]))

    assert kinds(live.poll(0.5)) == [expected]


def test_a_burst_of_audio_is_drained_over_several_polls_without_dropping_it():
    audio = base64.b64encode(b"pcm").decode("ascii")
    connector = FakeConnector([frame("output.audio.append", data=audio) for _ in range(100)])
    live = open_backend(connector)

    first = live.poll(0.5)
    second = live.poll(0.5)

    assert kinds(first) == [EventKind.AUDIO] * 64
    assert kinds(second) == [EventKind.AUDIO] * 36
    assert connector.socket.closed is False


def test_a_flood_of_ignored_events_never_ends_the_session():
    connector = FakeConnector([frame("usage_update") for _ in range(200)])
    live = open_backend(connector)

    for _ in range(4):
        assert live.poll(0.5) == []

    assert connector.socket.closed is False


def test_an_unknown_event_kind_is_ignored_and_logged_once_without_its_content(caplog):
    connector = FakeConnector([
        frame("unknown.event", secret="never logged"),
        frame("unknown.event", secret="never logged"),
    ])
    live = open_backend(connector)

    with caplog.at_level("WARNING"):
        events = live.poll(0.5)

    assert events == []
    assert caplog.text.count("unknown.event") == 1
    assert "never logged" not in caplog.text
    assert connector.socket.closed is False


def test_a_receive_error_fails_closed():
    connector = FakeConnector()
    live = open_backend(connector)
    connector.socket.receive_error = OSError("boom")

    assert kinds(live.poll(0.0)) == [EventKind.FAILED]


def test_a_send_error_raises_realtime_error():
    connector = FakeConnector()
    live = open_backend(connector)
    connector.socket.send_error = OSError("boom")

    with pytest.raises(RealtimeError):
        live.send_text("hi")


def test_sending_or_polling_before_open_fails_closed():
    live = GeminiLive(FakeConnector(), "key", MODEL)

    with pytest.raises(RealtimeError):
        live.send_audio(b"\x00")
    with pytest.raises(RealtimeError):
        live.poll(0.0)


def test_opening_a_socket_that_fails_raises_and_never_opens():
    live = GeminiLive(FakeConnector(failure=OSError("no route")), "key", MODEL)

    with pytest.raises(RealtimeError):
        live.open(make_setup())


def test_oversized_frames_are_refused_before_sending():
    connector = FakeConnector()
    live = open_backend(connector)

    with pytest.raises(RealtimeError):
        live.send_picture(b"\x00" * 2_000_000)

    assert len(connector.socket.frames) == 1


def test_close_cancels_once_and_never_raises():
    connector = FakeConnector()
    live = open_backend(connector)

    live.close()
    live.close()

    assert connector.socket.closed is True
    assert [entry["event_type"] for entry in connector.socket.frames] == [
        "interaction.create", "interaction.cancel",
    ]


def test_close_never_raises_even_when_the_socket_fails():
    connector = FakeConnector()
    live = open_backend(connector)
    connector.socket.send_error = OSError("boom")

    live.close()

    assert connector.socket.closed is True
