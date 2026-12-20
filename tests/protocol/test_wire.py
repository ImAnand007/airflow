"""The protocol as types: the shared examples, the rejections, and the schema.

Both this core and every client read the same fixtures, so a record this module encodes
differently from what the document says fails here before it reaches a client.
"""
import json
from pathlib import Path

import pytest

from runtime import wire

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURES = json.loads((ROOT / "protocol" / "fixtures" / "messages.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((ROOT / "protocol" / "freefall-protocol.v1.json").read_text(encoding="utf-8"))

EXAMPLES = FIXTURES["client_to_core"] + FIXTURES["core_to_client"]


def as_object(example: dict) -> dict:
    """One fixture record on one line, the way both sides put it on the wire."""
    return json.loads(json.dumps(example))


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["type"] + str(i) for i, e in enumerate(EXAMPLES)])
def test_every_example_decodes_and_encodes_back_to_an_equal_record(example):
    record = wire.decode(json.dumps(example))

    assert record is not None
    assert wire.decode(wire.encode(record)) == record


def test_a_type_from_the_future_is_ignored():
    assert wire.decode('{"v":1,"type":"something_from_the_future","payload":1}') is None


def test_a_field_from_the_future_is_dropped_and_the_record_kept():
    record = wire.decode('{"v":1,"type":"state","value":"idle","a_field_from_the_future":true}')

    assert record == wire.State("idle")


@pytest.mark.parametrize("case", FIXTURES["rejected"], ids=[c["why"] for c in FIXTURES["rejected"]])
def test_a_rejected_record_raises_with_a_readable_reason(case):
    with pytest.raises(wire.WireError) as raised:
        wire.decode(json.dumps(case["record"]))

    assert str(raised.value)


def test_a_boolean_is_not_the_integer_version():
    with pytest.raises(wire.WireError):
        wire.decode('{"v":true,"type":"start"}')


def test_a_line_over_one_mib_is_rejected():
    line = '{"v":1,"type":"say","text":"' + "x" * wire.MAX_RECORD_BYTES + '"}'

    with pytest.raises(wire.WireError):
        wire.decode(line)


def test_the_version_is_the_integer_one():
    assert wire.decode('{"v":1,"type":"start"}') == wire.Start()
    assert wire.encode(wire.Start()) == '{"v":1,"type":"start"}'


# --------------------------------------------------------------------- the schema
def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate(instance, schema: dict, defs: dict) -> None:
    """The subset of JSON Schema draft 2020-12 this protocol uses, enough to walk the fixtures."""
    if "$ref" in schema:
        validate(instance, defs[schema["$ref"].rsplit("/", 1)[-1]], defs)
        return
    if "const" in schema and instance != schema["const"]:
        raise AssertionError(f"{instance!r} is not {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        raise AssertionError(f"{instance!r} is not one of {schema['enum']!r}")
    expected = schema.get("type")
    if expected == "object" and not isinstance(instance, dict):
        raise AssertionError(f"{instance!r} is not an object")
    if expected == "string" and not isinstance(instance, str):
        raise AssertionError(f"{instance!r} is not a string")
    if expected == "boolean" and not isinstance(instance, bool):
        raise AssertionError(f"{instance!r} is not a boolean")
    if expected == "array" and not isinstance(instance, list):
        raise AssertionError(f"{instance!r} is not an array")
    if expected == "integer" and (not isinstance(instance, int) or isinstance(instance, bool)):
        raise AssertionError(f"{instance!r} is not an integer")
    if expected == "number" and not _is_number(instance):
        raise AssertionError(f"{instance!r} is not a number")
    if "minimum" in schema and _is_number(instance) and instance < schema["minimum"]:
        raise AssertionError(f"{instance!r} is below {schema['minimum']}")
    if "maximum" in schema and _is_number(instance) and instance > schema["maximum"]:
        raise AssertionError(f"{instance!r} is above {schema['maximum']}")
    if "minItems" in schema and len(instance) < schema["minItems"]:
        raise AssertionError(f"{instance!r} is shorter than {schema['minItems']}")
    if "maxItems" in schema and len(instance) > schema["maxItems"]:
        raise AssertionError(f"{instance!r} is longer than {schema['maxItems']}")
    if isinstance(instance, list) and "items" in schema:
        for entry in instance:
            validate(entry, schema["items"], defs)
    if isinstance(instance, dict):
        for name, subschema in schema.get("properties", {}).items():
            if name in instance:
                validate(instance[name], subschema, defs)
        for name in schema.get("required", ()):
            if name not in instance:
                raise AssertionError(f"{instance!r} is missing {name!r}")
    for option in schema.get("oneOf", ()):
        matched = 0
        try:
            validate(instance, option, defs)
            matched += 1
        except AssertionError:
            pass
        if matched > 1:
            raise AssertionError(f"{instance!r} matches more than one shape")


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["type"] + str(i) for i, e in enumerate(EXAMPLES)])
def test_every_example_validates_against_the_schema(example):
    name = example["type"]

    validate(as_object(example), SCHEMA["$defs"][name], SCHEMA["$defs"])


def test_the_schema_and_the_types_agree():
    defs = set(SCHEMA["$defs"])
    records = set(wire.TYPE_NAMES)

    assert records <= defs
    assert defs - records == {"settings_values", "accounts_values", "changes"}


def test_the_version_is_a_constant_of_one():
    assert wire.PROTOCOL_VERSION == 1


def test_an_unknown_field_of_a_known_record_is_read_as_if_it_were_not_there():
    pairs = FIXTURES["tolerated"]
    assert pairs
    for pair in pairs:
        assert wire.decode(json.dumps(pair["record"])) == wire.decode(json.dumps(pair["as"]))
        assert wire.decode(json.dumps(pair["as"])) is not None


def test_a_draw_carries_its_time_to_live():
    record = wire.decode('{"v":1,"type":"overlay","op":"draw","shape":"arrow","frame":[1,2,3,4],'
                         '"label":"Exportar","ms":6000}')

    assert record == wire.Overlay("draw", frame=(1.0, 2.0, 3.0, 4.0), label="Exportar", shape="arrow", ms=6000.0)
    assert wire.decode(wire.encode(record)) == record


def test_a_note_keeps_the_text_the_frame_and_the_time():
    record = wire.decode('{"v":1,"type":"overlay","op":"note","text":"Este botón exporta",'
                         '"frame":[640,52,88,28],"ms":7000}')

    assert record == wire.Overlay("note", frame=(640.0, 52.0, 88.0, 28.0), text="Este botón exporta", ms=7000.0)
    assert wire.decode(wire.encode(record)) == record


def test_a_shape_a_client_does_not_know_is_a_box():
    record = wire.decode('{"v":1,"type":"overlay","op":"draw","shape":"spiral","frame":[1,2,3,4],"label":"x"}')

    assert record == wire.Overlay("draw", frame=(1.0, 2.0, 3.0, 4.0), label="x", shape="box")


def test_the_look_switch_round_trips_through_a_change():
    record = wire.decode('{"v":1,"type":"settings_set","changes":{"look":true}}')

    assert record == wire.SettingsSet(wire.Changes(look=True))
    assert wire.decode(wire.encode(record)) == record


def test_a_settings_record_without_look_reads_it_as_on():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')

    assert record.settings.look is True


def test_a_settings_record_without_background_reads_it_as_on():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')

    assert record.settings.background is True


def test_a_settings_record_that_still_says_speak_answers_is_read_without_it() -> None:
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto","speak_answers":true}}')

    assert "speak_answers" not in json.loads(wire.encode(record))["settings"]


def test_schema_describes_optional_repetitions_and_omits_voice_output() -> None:
    definitions = SCHEMA["$defs"]
    action = definitions["action"]

    assert action["properties"]["count"] == {"type": "integer", "minimum": 1}
    assert "count" not in action["required"]
    for name in ("settings_values", "changes"):
        assert "speak_answers" not in definitions[name]["properties"]


def test_an_action_carries_its_repetition_count() -> None:
    record = wire.decode('{"v":1,"type":"action","line":"press","status":"done","step":2,"of":3,"count":5}')

    assert record == wire.Action("press", "done", step=2, of=3, count=5)
    assert wire.decode(wire.encode(record)) == record


@pytest.mark.parametrize("count", [0, -1, True, 1.5])
def test_a_repetition_count_must_be_a_positive_integer(count: object) -> None:
    record = {"v": 1, "type": "action", "line": "press", "status": "done", "count": count}

    with pytest.raises(wire.WireError):
        wire.decode(json.dumps(record))


def test_the_browser_commands_switch_round_trips_through_a_change() -> None:
    record = wire.decode('{"v":1,"type":"settings_set","changes":{"browser_commands":true}}')

    assert record == wire.SettingsSet(wire.Changes(browser_commands=True))
    assert wire.decode(wire.encode(record)) == record


def test_a_settings_record_without_browser_commands_reads_it_as_off() -> None:
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')

    assert record.settings.browser_commands is False


def test_a_state_carries_whether_a_check_is_running_and_whether_it_guides() -> None:
    record = wire.decode('{"v":1,"type":"state","value":"thinking","checking":true,"guiding":true}')

    assert record == wire.State("thinking", checking=True, guiding=True)
    assert wire.decode(wire.encode(record)) == record


def test_a_state_without_the_two_flags_omits_them() -> None:
    assert json.loads(wire.encode(wire.State("idle"))) == {"v": 1, "type": "state", "value": "idle"}


def test_a_looked_record_carries_only_the_app_and_whether_it_was_a_surface():
    record = wire.decode('{"v":1,"type":"looked","app":"Figma","surface":false}')

    assert record == wire.Looked("Figma", False)
    assert json.loads(wire.encode(record)) == {"v": 1, "type": "looked", "app": "Figma", "surface": False}
