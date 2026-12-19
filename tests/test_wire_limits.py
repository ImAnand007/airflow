import io
import time
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from runtime import server, wire
from runtime.safety import Risk
from runtime.server import WireConfirmer

SECRET_MARKER = "synthetic-secret-marker-wire-limits"
MAX_ERROR_LENGTH = 200
SAY_PREFIX = '{"v":1,"type":"say","text":"'
SAY_SUFFIX = '"}'


def test_encode_accepts_a_record_at_the_byte_limit() -> None:
    size = wire.MAX_RECORD_BYTES - len(SAY_PREFIX.encode("utf-8")) - len(SAY_SUFFIX)
    record = wire.Say("x" * size)

    line = wire.encode(record)

    assert len(line.encode("utf-8")) == wire.MAX_RECORD_BYTES
    assert wire.decode(line) == record


def test_encode_rejects_a_record_one_byte_over_the_limit() -> None:
    size = wire.MAX_RECORD_BYTES - len(SAY_PREFIX.encode("utf-8")) - len(SAY_SUFFIX) + 1
    record = wire.Say(SECRET_MARKER + "x" * (size - len(SECRET_MARKER)))

    with pytest.raises(wire.WireError) as raised:
        wire.encode(record)

    assert SECRET_MARKER not in str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


@pytest.mark.parametrize("character", ["é", "😀"])
def test_encode_counts_the_utf8_bytes_of_a_record_not_its_characters(character: str) -> None:
    record = wire.Say(character * (wire.MAX_RECORD_BYTES // 2 + 1))

    with pytest.raises(wire.WireError):
        wire.encode(record)


def test_encode_accepts_a_multibyte_record_at_the_byte_limit() -> None:
    overhead = len(SAY_PREFIX.encode("utf-8")) + len(SAY_SUFFIX)
    size = (wire.MAX_RECORD_BYTES - overhead) // 2
    record = wire.Say("é" * size)

    line = wire.encode(record)

    assert len(line) < wire.MAX_RECORD_BYTES
    assert len(line.encode("utf-8")) == overhead + size * 2
    assert wire.decode(line) == record


@pytest.mark.parametrize(
    "record",
    [
        wire.Level(float("nan")),
        wire.Level(float("inf")),
        wire.ConfirmRequest("c-1", "Delete?", "delete", float("-inf")),
        wire.Overlay("ring", frame=(0.0, float("nan"), 1.0, 1.0), label="", ms=1.0),
        wire.Overlay("note", text="hi", ms=float("inf")),
    ],
    ids=["level-nan", "level-infinity", "confirm-negative-infinity", "frame-nan", "note-infinity"],
)
def test_encode_rejects_nonfinite_numbers(record: object) -> None:
    with pytest.raises(wire.WireError):
        wire.encode(record)


@pytest.mark.parametrize(
    "record",
    [
        wire.Say(SECRET_MARKER + chr(0xD800)),
        wire.Overlay("note", text=SECRET_MARKER + chr(0xDFFF)),
    ],
    ids=["say", "note"],
)
def test_encode_rejects_invalid_unicode_without_echoing_it(record: object) -> None:
    with pytest.raises(wire.WireError) as raised:
        wire.encode(record)

    assert SECRET_MARKER not in str(raised.value)


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_decode_rejects_nonfinite_numbers(number: str) -> None:
    line = '{"v":1,"type":"confirm_request","id":"c-1","question":"Delete?","risk":"delete","timeout_s":' + number + "}"

    with pytest.raises(wire.WireError):
        wire.decode(line)


def test_decode_rejects_invalid_unicode() -> None:
    escaped = '{"v":1,"type":"say","text":"\\ud800"}'
    literal = '{"v":1,"type":"say","text":"' + chr(0xD800) + '"}'

    for line in (escaped, literal):
        with pytest.raises(wire.WireError):
            wire.decode(line)


class FakeSettings:
    def read(self) -> wire.Settings:
        return wire.Settings()


class FakePermissions:
    def status(self) -> dict[str, object]:
        return {}


class FakeFlag:
    def set(self) -> None:
        pass


class EmittingService:
    def __init__(self, on_event: Callable[[str, dict], None]) -> None:
        self.on_event = on_event
        self.stop_flag = FakeFlag()
        self.warnings: list[str] = []

    def start(self) -> None:
        self.on_event("answer", {"text": SECRET_MARKER + "x" * wire.MAX_RECORD_BYTES, "lang": "en"})

    def close(self) -> None:
        pass


def test_the_server_reports_an_unencodable_record_and_keeps_serving() -> None:
    output = io.StringIO()
    errors = io.StringIO()
    lines = iter([
        '{"v":1,"type":"start"}',
        '{"v":1,"type":"permissions_check"}',
        '{"v":1,"type":"quit"}',
    ])
    instance = server.Server(
        lambda **kwargs: EmittingService(kwargs["on_event"]),
        lines,
        output,
        error_writer=errors,
        settings=FakeSettings(),
        permissions=FakePermissions(),
        presence=lambda: (False, None),
    )

    assert instance.serve() == 0

    records = [wire.decode(line) for line in output.getvalue().splitlines()]
    error = next(record for record in records if isinstance(record, wire.Error))
    assert error.fatal is False
    assert error.message == "WireError"
    assert len(error.message) <= MAX_ERROR_LENGTH
    assert any(isinstance(record, wire.Permissions) for record in records)
    assert any(isinstance(record, wire.Bye) for record in records)
    assert SECRET_MARKER not in output.getvalue()
    assert SECRET_MARKER not in errors.getvalue()
    assert "cannot be encoded" in errors.getvalue()


def test_a_confirmation_that_cannot_be_encoded_denies_without_waiting() -> None:
    output = io.StringIO()
    errors = io.StringIO()
    instance = server.Server(
        lambda **_: SimpleNamespace(),
        [],
        output,
        error_writer=errors,
        settings=FakeSettings(),
        confirm_timeout=30.0,
    )
    question = SECRET_MARKER + "x" * wire.MAX_RECORD_BYTES
    started = time.monotonic()

    accepted = instance._confirmer.ask(question, Risk("delete", "note"), "en")
    elapsed = time.monotonic() - started

    assert accepted is False
    assert elapsed < 1.0
    records = [wire.decode(line) for line in output.getvalue().splitlines()]
    assert records == [wire.Error("WireError", False)]
    assert SECRET_MARKER not in output.getvalue()
    assert SECRET_MARKER not in errors.getvalue()


def test_a_confirmation_send_that_returns_false_denies_without_waiting() -> None:
    sent: list[object] = []

    def send(record: object) -> bool:
        sent.append(record)
        return False

    confirmer = WireConfirmer(send, timeout=30.0)
    started = time.monotonic()

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")
    elapsed = time.monotonic() - started

    assert accepted is False
    assert elapsed < 1.0
    assert len(sent) == 1
    assert isinstance(sent[0], wire.ConfirmRequest)


def test_a_confirmation_send_that_raises_wire_error_denies_without_waiting() -> None:
    def send(record: object) -> None:
        raise wire.WireError("too large")

    confirmer = WireConfirmer(send, timeout=30.0)
    started = time.monotonic()

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")
    elapsed = time.monotonic() - started

    assert accepted is False
    assert elapsed < 1.0


def test_a_send_callback_returning_none_still_delivers_an_answer() -> None:
    records: list[object] = []
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)

    confirmer = WireConfirmer(send, timeout=2.0)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is True
    assert records[1:] == [wire.ConfirmClosed(request.id, "answered")]
