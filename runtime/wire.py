from __future__ import annotations

import json

from runtime.wire_values import (
    SIMPLE_READERS, encode_utf8, read_enum, read_frame, read_number, read_string,
)
from runtime.wiretypes import (
    ACCOUNT_VALUES as ACCOUNT_VALUES, ACTIVATION_MODES, CLOSE_REASONS, CLOUD_VALUES, CONVERSATION_VALUES, DRAW_SHAPES,
    MAX_RECORD_BYTES, MODE_VALUES, OVERLAY_OPS, PERMISSION_STATES, PROTOCOL_VERSION, RISKS,
    SETTINGS_FIELDS as SETTINGS_FIELDS, STATES, WireError, Accounts, AccountsChanged, Action, Answer, Background, Bye,
    Cancel, Changes, ConfirmClosed, ConfirmReply, ConfirmRequest, Download, Error, Hello, HistoryClear, HistoryCleared,
    KeySet, Learned, LearnedApp, LearnedExport, LearnedImport, LearnedList, Level, Looked, Models, ModelsList, Overlay,
    Permissions, PermissionsCheck, ProfileReload, Quit, Ready, Say, Settings, SettingsChanged, SettingsSet, Start,
    Spent, State, Stop, Transcript, Vendor, Warning,
)

_VALUE_SHAPES = ("settings_values", "accounts_values", "changes", "background", "spent", "vendor", "learned_app")
_MAXIMUM_JSON_DEPTH = 256
_SHARED_SETTINGS_FIELDS = (("look_always", "boolean", False, ()), ("judge", "boolean", False, ()),
                           ("judge_model", "single_line", False, ()), ("look_strict", "boolean", False, ()),
                           ("idle_release", "boolean", False, ()), ("metrics", "boolean", False, ()),
                           ("most_usd", "dollars", False, ()), ("shipped_skills", "boolean", False, ()))

# name -> (dataclass, ((field, kind, required, choices), ...)); "kind" is a simple type or "object"
# with the shape to recurse into. `overlay` is validated on its own because its fields follow `op`.
_SHAPES: dict[str, tuple] = {
    "hello": (Hello, (("client", "string", True, ()), ("client_version", "string", True, ()))),
    "start": (Start, ()),
    "stop": (Stop, ()),
    "cancel": (Cancel, ()),
    "say": (Say, (("text", "string", True, ()), ("lang", "string", False, ()))),
    "settings_set": (SettingsSet, (("changes", "object", True, ("changes",)),)),
    "key_set": (KeySet, (("vendor", "string", True, ()), ("value", "string", True, ()))),
    "models_list": (ModelsList, (("vendor", "string", True, ()),)),
    "confirm_reply": (ConfirmReply, (("id", "string", True, ()), ("accept", "boolean", True, ()))),
    "permissions_check": (PermissionsCheck, ()),
    "history_clear": (HistoryClear, ()),
    "learned_list": (LearnedList, ()),
    "learned_export": (LearnedExport, (("path", "string", True, ()),)),
    "learned_import": (LearnedImport, (("path", "string", True, ()),)),
    "profile_reload": (ProfileReload, ()),
    "quit": (Quit, ()),
    "ready": (Ready, (("core_version", "string", True, ()),
                      ("settings", "object", True, ("settings_values",)),
                      ("languages", "languages", True, ()),
                      ("accounts", "object", True, ("accounts_values",)))),
    "state": (State, (("value", "enum", True, STATES), ("spent", "object", False, ("spent",)),
                      ("background", "object", False, ("background",)), ("checking", "boolean", False, ()),
                      ("guiding", "boolean", False, ()), ("failed", "boolean", False, ()))),
    "transcript": (Transcript, (("text", "string", True, ()), ("lang", "string", True, ()),
                                ("final", "boolean", True, ()))),
    "action": (Action, (("line", "string", True, ()), ("status", "string", True, ()),
                        ("description", "string", False, ()), ("app", "string", False, ()),
                        ("step", "positive_integer", False, ()), ("of", "positive_integer", False, ()),
                        ("count", "positive_integer", False, ()))),
    "answer": (Answer, (("text", "string", True, ()), ("lang", "string", True, ()))),
    "confirm_request": (ConfirmRequest, (("id", "string", True, ()), ("question", "string", True, ()),
                                         ("risk", "enum", True, RISKS), ("timeout_s", "number", True, ()),
                                         ("detail", "string", False, ()))),
    "confirm_closed": (ConfirmClosed, (("id", "string", True, ()), ("reason", "enum", True, CLOSE_REASONS))),
    "overlay": (Overlay, ()),
    "download": (Download, (("name", "string", True, ()), ("done", "integer", True, ()),
                            ("total", "integer", True, ()))),
    "permissions": (Permissions, (("accessibility", "enum", True, PERMISSION_STATES),
                                  ("microphone", "enum", True, PERMISSION_STATES),
                                  ("screen_recording", "enum", True, PERMISSION_STATES),
                                  ("automation", "enum", True, PERMISSION_STATES))),
    "settings": (SettingsChanged, (("settings", "object", True, ("settings_values",)),)),
    "models": (Models, (("vendor", "string", True, ()), ("ids", "strings", True, ()))),
    "warning": (Warning, (("message", "string", True, ()),)),
    "error": (Error, (("message", "string", True, ()), ("fatal", "boolean", True, ()),
                      ("reason", "string", False, ()))),
    "bye": (Bye, ()),
    "history_cleared": (HistoryCleared, (("entries", "integer", True, ()),)),
    "learned": (Learned, (("file", "string", True, ()), ("shared", "integer", False, ()),
                          ("shipped", "integer", False, ()), ("apps", "objects", True, ("learned_app",)))),
    "learned_app": (LearnedApp, (("name", "string", True, ()), ("skills", "integer", True, ()))),
    "level": (Level, (("value", "unit", True, ()),)),
    "looked": (Looked, (("app", "string", True, ()), ("surface", "boolean", True, ()))),
    "settings_values": (Settings, (("language", "string", True, ()),
                                   ("activation", "enum", True, ACTIVATION_MODES),
                                   ("hold_key", "string", True, ()),
                                   ("cloud", "enum", True, CLOUD_VALUES),
                                   ("account", "account", True, ()),
                                   ("background", "boolean", False, ()),
                                   ("show_targets", "boolean", False, ()),
                                   ("look", "boolean", False, ()),
                                   ("mode", "enum", False, MODE_VALUES),
                                   ("speak_replies", "boolean", False, ()),
                                   ("conversation", "enum", False, CONVERSATION_VALUES),
                                   ("conversation_failed", "boolean", False, ()),
                                   *_SHARED_SETTINGS_FIELDS)),
    "accounts": (AccountsChanged, (("accounts", "object", True, ("accounts_values",)),)),
    "accounts_values": (Accounts, (("claude", "boolean", True, ()), ("chatgpt", "boolean", True, ()),
                                   ("key", "boolean", True, ()), ("vendors", "objects", False, ("vendor",)))),
    "vendor": (Vendor, (("name", "string", True, ()), ("key_env", "nullable_string", True, ()),
                        ("local", "boolean", True, ()), ("usable", "boolean", True, ()))),
    "background": (Background, (("app", "string", True, ()),)),
    "spent": (Spent, (("model", "string", True, ()), ("cost_usd", "number", False, ()),
                      ("cost_unknown", "boolean", False, ()))),
    "changes": (Changes, (("language", "string", False, ()),
                          ("activation", "enum", False, ACTIVATION_MODES),
                          ("hold_key", "string", False, ()), ("cloud", "enum", False, CLOUD_VALUES),
                          ("account", "account", False, ()),
                          ("background", "boolean", False, ()), ("show_targets", "boolean", False, ()),
                          ("look", "boolean", False, ()), ("mode", "enum", False, MODE_VALUES),
                          ("speak_replies", "boolean", False, ()),
                          ("conversation", "enum", False, CONVERSATION_VALUES), *_SHARED_SETTINGS_FIELDS)),
}
TYPE_NAMES = frozenset(_SHAPES) - frozenset(_VALUE_SHAPES)
_KIND_OF = {model: name for name, (model, _) in _SHAPES.items() if name in TYPE_NAMES}


def decode(line: str | bytes) -> object | None:
    """One line of JSON -> a record; None to ignore an unknown type; WireError to reject."""
    raw = _as_object(line)
    if type(raw.get("v")) is not int or raw["v"] != PROTOCOL_VERSION:
        raise WireError(f'a record needs "v": {PROTOCOL_VERSION}')
    kind = raw.get("type")
    if not isinstance(kind, str):
        raise WireError('a record needs a string "type"')
    if kind not in TYPE_NAMES:
        return None
    if kind == "overlay":
        return _decode_overlay(raw)
    model, spec = _SHAPES[kind]
    return model(**_decode_fields(raw, spec, kind))


def encode(record: object) -> str:
    """A record -> one line of JSON, with no trailing newline."""
    kind = _KIND_OF.get(type(record))
    if kind is None:
        raise WireError(f"{type(record).__name__} is not a protocol record")
    if kind == "overlay":
        payload = _encode_overlay(record)
    else:
        payload = {"v": PROTOCOL_VERSION, "type": kind, **_encode_fields(record, _SHAPES[kind][1])}
    try:
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        encoded = line.encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        raise WireError(f"{type(record).__name__} cannot be encoded") from error
    if len(encoded) > MAX_RECORD_BYTES:
        raise WireError(f"a record is at most {MAX_RECORD_BYTES} bytes")
    return line


def _decode_fields(raw: dict, spec: tuple, where: str) -> dict:
    values = {}
    for name, kind, required, choices in spec:
        if name in raw:
            values[name] = _read(kind, raw[name], choices, f"{where}.{name}")
        elif required:
            raise WireError(f"{where} needs a {name}")
    return values


def _encode_fields(record: object, spec: tuple) -> dict:
    out = {}
    for name, kind, required, choices in spec:
        value = getattr(record, name)
        if value is not None or required:
            out[name] = _write(kind, value, choices, name)
    return out


def _read(kind: str, value: object, choices: tuple, where: str) -> object:
    if kind == "enum":
        return read_enum(value, choices, where)
    if kind == "account":
        return _read_account(value, where)
    if kind == "nullable_string":
        return None if value is None else read_string(value, where)
    if kind == "object":
        return _decode_object(value, choices[0], where)
    if kind == "objects":
        return _read_objects(value, choices[0], where)
    return SIMPLE_READERS[kind](value, where)


def _write(kind: str, value: object, choices: tuple, where: str) -> object:
    if kind == "account" or kind == "nullable_string":
        return None if value is None else read_string(value, where)
    if kind == "object":
        return _encode_fields(value, _SHAPES[choices[0]][1])
    if kind == "objects":
        return [_encode_fields(entry, _SHAPES[choices[0]][1]) for entry in value]
    return SIMPLE_READERS[kind](value, where)


def _read_account(value: object, where: str) -> str:
    """A vendor name, `auto`, `none`, or a `vendor:model` spec, read against today's vendors."""
    from runtime import vendors
    text = read_string(value, where)
    if vendors.is_account(text):
        return text
    raise WireError(f"{where} must be a vendor name or vendor:model")


def _read_objects(value: object, shape: str, where: str) -> tuple:
    if not isinstance(value, list):
        raise WireError(f"{where} must be a list")

    return tuple(_decode_object(entry, shape, f"{where}[{index}]") for index, entry in enumerate(value))


def _decode_object(value: object, shape: str, where: str) -> object:
    if not isinstance(value, dict):
        raise WireError(f"{where} must be an object")
    model, spec = _SHAPES[shape]
    return model(**_decode_fields(value, spec, where))


def _as_object(line: str | bytes) -> dict:
    if isinstance(line, (bytes, bytearray)):
        try:
            line = bytes(line).decode("utf-8")
        except UnicodeDecodeError as error:
            raise WireError(f"the line is not UTF-8 ({error})") from error
    if not isinstance(line, str):
        raise WireError("a record is a string or UTF-8 bytes")
    text = line.rstrip("\r\n")
    encoded = encode_utf8(text, "the line")
    if len(encoded) > MAX_RECORD_BYTES:
        raise WireError(f"a record is at most {MAX_RECORD_BYTES} bytes")
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError) as error:
        raise WireError(f"the line is not JSON ({error})") from error
    if not isinstance(raw, dict):
        raise WireError("a record is one JSON object")

    _check_nesting_depth(raw)

    return raw


def _check_nesting_depth(raw: object) -> None:
    pending: list[tuple[object, int]] = [(raw, 0)]
    while pending:
        current, depth = pending.pop()
        if not isinstance(current, (dict, list)):
            continue
        if depth >= _MAXIMUM_JSON_DEPTH:
            raise WireError("the line is not JSON (it nests too deeply)")
        children = current.values() if isinstance(current, dict) else current
        pending.extend((entry, depth + 1) for entry in children if isinstance(entry, (dict, list)))


def _decode_overlay(raw: dict) -> Overlay:
    op = read_enum(raw.get("op"), OVERLAY_OPS, "overlay.op")
    if op == "clear":
        return Overlay(op="clear")
    if op == "note":
        return _decode_note(raw)
    frame = read_frame(raw.get("frame"), "overlay.frame")
    label = "" if "label" not in raw else read_string(raw["label"], "overlay.label")
    if op == "draw":
        shape = read_string(raw.get("shape"), "overlay.shape")
        if shape not in DRAW_SHAPES:
            shape = "box"
        return Overlay(op="draw", frame=frame, label=label, shape=shape, ms=_optional_ms(raw))
    ms = 1200.0 if "ms" not in raw else read_number(raw["ms"], "overlay.ms")
    return Overlay(op="ring", frame=frame, label=label, ms=ms)


def _decode_note(raw: dict) -> Overlay:
    text = read_string(raw.get("text"), "overlay.text")
    frame = read_frame(raw["frame"], "overlay.frame") if "frame" in raw else None
    return Overlay(op="note", frame=frame, text=text, ms=_optional_ms(raw))


def _optional_ms(raw: dict) -> float | None:
    return None if "ms" not in raw else read_number(raw["ms"], "overlay.ms")


def _encode_overlay(record: Overlay) -> dict:
    payload = {"v": PROTOCOL_VERSION, "type": "overlay", "op": record.op}
    if record.op == "ring":
        payload.update(frame=list(read_frame(record.frame, "overlay.frame")),
                       label=read_string(record.label, "overlay.label"),
                       ms=1200.0 if record.ms is None else read_number(record.ms, "overlay.ms"))
    elif record.op == "draw":
        payload.update(shape=read_string(record.shape, "overlay.shape"),
                       frame=list(read_frame(record.frame, "overlay.frame")),
                       label=read_string(record.label, "overlay.label"))
        _write_optional_ms(payload, record.ms)
    elif record.op == "note":
        payload["text"] = read_string(record.text, "overlay.text")
        if record.frame is not None:
            payload["frame"] = list(read_frame(record.frame, "overlay.frame"))
        _write_optional_ms(payload, record.ms)
    return payload


def _write_optional_ms(payload: dict, ms: float | None) -> None:
    if ms is not None:
        payload["ms"] = read_number(ms, "overlay.ms")
