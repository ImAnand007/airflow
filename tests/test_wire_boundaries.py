import pytest

from runtime import wire

HUGE_INTEGER = 10 ** 400
HUGE_DIGITS = str(HUGE_INTEGER)
SYNTHETIC_MARKER = "synthetic-boundary-marker-4c1e"
MAX_ERROR_LENGTH = 200


@pytest.mark.parametrize(
    "line",
    [
        '{"v":1,"type":"confirm_request","id":"c-1","question":"Delete?","risk":"delete","timeout_s":'
        + HUGE_DIGITS + "}",
        '{"v":1,"type":"level","value":' + HUGE_DIGITS + "}",
        '{"v":1,"type":"overlay","op":"ring","frame":[' + HUGE_DIGITS + ',0,0,1],"label":""}',
        '{"v":1,"type":"overlay","op":"ring","frame":[0,0,1,1],"label":"","ms":' + HUGE_DIGITS + "}",
        '{"v":1,"type":"overlay","op":"note","text":"hi","ms":' + HUGE_DIGITS + "}",
    ],
    ids=["confirm-request", "level", "overlay-frame", "overlay-ring-ms", "overlay-note-ms"],
)
def test_decode_rejects_a_number_that_cannot_convert_to_a_finite_float(line: str) -> None:
    with pytest.raises(wire.WireError) as raised:
        wire.decode(line)

    assert str(raised.value)
    assert HUGE_DIGITS not in str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


@pytest.mark.parametrize(
    "record",
    [
        wire.Level(HUGE_INTEGER),
        wire.ConfirmRequest("c-1", "Delete?", "delete", HUGE_INTEGER),
        wire.Overlay("ring", frame=(HUGE_INTEGER, 0.0, 1.0, 1.0), label="", ms=1.0),
        wire.Overlay("ring", frame=(0.0, 0.0, 1.0, 1.0), label="", ms=HUGE_INTEGER),
        wire.Overlay("note", text="hi", ms=HUGE_INTEGER),
    ],
    ids=["level", "confirm-request", "overlay-frame", "overlay-ring-ms", "overlay-note-ms"],
)
def test_encode_rejects_a_number_that_cannot_convert_to_a_finite_float(record: object) -> None:
    with pytest.raises(wire.WireError) as raised:
        wire.encode(record)

    assert str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


def test_decode_rejects_a_deeply_nested_record_with_wire_error() -> None:
    depth = 600
    line = '{"v":1,"type":"start","future":' + "[" * depth + "]" * depth + "}"
    assert len(line) < wire.MAX_RECORD_BYTES

    with pytest.raises(wire.WireError) as raised:
        wire.decode(line)

    assert str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


def test_decode_rejects_a_deeply_nested_record_without_echoing_its_content() -> None:
    depth = 600
    line = '{"v":1,"type":"start","' + SYNTHETIC_MARKER + '":' + "[" * depth + "]" * depth + "}"

    with pytest.raises(wire.WireError) as raised:
        wire.decode(line)

    assert SYNTHETIC_MARKER not in str(raised.value)


def test_decode_rejects_a_surrogate_escape_without_echoing_its_content() -> None:
    line = '{"v":1,"type":"say","text":"' + SYNTHETIC_MARKER + '\\ud800"}'

    with pytest.raises(wire.WireError) as raised:
        wire.decode(line)

    assert SYNTHETIC_MARKER not in str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


def test_decode_rejects_a_surrogate_inside_a_string_list() -> None:
    line = (
        '{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
        '"hold_key":"right_option","cloud":"auto","account":"auto","private_apps":["\\ud800"]}}'
    )

    with pytest.raises(wire.WireError):
        wire.decode(line)


def test_decode_accepts_valid_multibyte_and_emoji_text() -> None:
    record = wire.Say("hola, é, 漢字 and 😀")

    assert wire.decode(wire.encode(record)) == record


def test_an_error_names_the_schema_field_without_echoing_an_unknown_field_name() -> None:
    line = '{"v":1,"type":"say","text":7,"' + SYNTHETIC_MARKER + '":"x"}'

    with pytest.raises(wire.WireError) as raised:
        wire.decode(line)

    assert "say.text" in str(raised.value)
    assert SYNTHETIC_MARKER not in str(raised.value)
