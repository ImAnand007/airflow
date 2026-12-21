from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from runtime.host.windows import Bridge, Transport, bridge


class FakeNativeLibrary:
    def __init__(self, status: int, answer: bytes) -> None:
        self.status = status
        self.answer = answer
        self.calls: list[tuple[str, bytes]] = []

    def call(self, operation: str, payload: bytes) -> tuple[int, bytes]:
        self.calls.append((operation, payload))

        return self.status, self.answer


class FakeBridge(Bridge):
    def __init__(self, native: FakeNativeLibrary) -> None:
        super().__init__()
        self.native = native

    def _library(self) -> bridge.Library:
        return self.native


def test_bridge_sends_the_operation_and_a_compact_json_object() -> None:
    native = FakeNativeLibrary(bridge.STATUS_OK, b"1")
    answer = FakeBridge(native).call("system.version", {})

    assert answer == 1
    assert native.calls == [("system.version", b"{}")]


def test_bridge_decodes_a_native_object_into_a_dictionary() -> None:
    native = FakeNativeLibrary(bridge.STATUS_OK, b'{"window":"Freefall"}')

    assert FakeBridge(native).call("screen.window", {"pid": 7}) == {"window": "Freefall"}


def test_bridge_raises_oserror_when_the_native_call_is_rejected() -> None:
    native = FakeNativeLibrary(1, b"")

    with pytest.raises(OSError):
        FakeBridge(native).call("printer.queue", {})


def test_bridge_raises_oserror_when_the_native_answer_is_malformed() -> None:
    native = FakeNativeLibrary(bridge.STATUS_OK, b"{")

    with pytest.raises(OSError):
        FakeBridge(native).call("system.version", {})


def test_encode_request_keeps_non_ascii_text_in_utf8() -> None:
    payload = {"text": "abrí la ventana"}

    request = bridge.encode_request("type.text", payload)

    assert json.loads(request) == payload
    assert "abrí".encode() in request


def test_decode_reply_rejects_a_status_that_is_not_success() -> None:
    with pytest.raises(OSError):
        bridge.decode_reply(2, b"1")


def test_decode_reply_rejects_non_finite_numbers() -> None:
    for answer in (b"NaN", b"Infinity", b"-Infinity", b'{"value": NaN}'):
        with pytest.raises(OSError):
            bridge.decode_reply(bridge.STATUS_OK, answer)


def test_decode_reply_rejects_malformed_utf8() -> None:
    with pytest.raises(OSError):
        bridge.decode_reply(bridge.STATUS_OK, b"\xff\xfe")


def test_decode_reply_rejects_a_reply_over_the_message_limit() -> None:
    oversized = b"0" * (bridge.MAXIMUM_MESSAGE_BYTES + 1)

    with pytest.raises(OSError):
        bridge.decode_reply(bridge.STATUS_OK, oversized)


def test_message_limit_counts_the_operation_and_the_payload() -> None:
    limit = bridge.MAXIMUM_MESSAGE_BYTES

    assert bridge.is_within_message_limit(limit, 0)
    assert bridge.is_within_message_limit(0, limit)
    assert not bridge.is_within_message_limit(limit, 1)
    assert not bridge.is_within_message_limit(1, limit)


def test_library_path_uses_the_interpreter_folder() -> None:
    folder = os.path.dirname(os.path.abspath(sys.executable))

    assert bridge.library_path() == os.path.join(folder, "freefall_native.dll")


def test_load_library_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        bridge.load_library(str(tmp_path / "freefall_native.dll"))


def test_load_library_refuses_a_relative_path() -> None:
    with pytest.raises(OSError):
        bridge.load_library("freefall_native.dll")


def _is_transport(bridge_transport: Transport) -> str:
    return bridge_transport.call("system.version", {"answer": True})["value"]


def test_transport_accepts_a_fake_through_the_protocol() -> None:
    native = FakeNativeLibrary(bridge.STATUS_OK, b'{"value":"ok"}')

    assert _is_transport(FakeBridge(native)) == "ok"
