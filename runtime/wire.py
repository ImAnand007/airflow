from __future__ import annotations

import json
from dataclasses import dataclass

PROTOCOL_VERSION = 1
MAX_RECORD_BYTES = 1024 * 1024
STATES = ("loading", "idle", "listening", "thinking", "acting", "stopped")
RISKS = ("send", "delete", "pay", "credentials", "terminal", "install", "model", "board")
CLOSE_REASONS = ("answered", "timeout", "cancelled")
PERMISSION_STATES = ("granted", "denied", "unknown")
ACTIVATION_MODES = ("hold", "wake", "always")
CLOUD_VALUES = ("auto", "off")
ACCOUNT_VALUES = ("auto", "claude", "chatgpt", "key", "gemini", "vercel", "none")
OVERLAY_OPS = ("ring", "draw", "note", "clear")
DRAW_SHAPES = ("circle", "box", "underline", "highlight", "arrow", "text")
SETTINGS_FIELDS = ("language", "activation", "hold_key", "cloud", "account",
                   "background", "show_targets", "look")
PRIVACY_KINDS = ("app", "site")
_VALUE_SHAPES = ("settings_values", "accounts", "changes", "background")


class WireError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    language: str = "auto"
    activation: str = "hold"
    hold_key: str = "right_option"
    cloud: str = "auto"
    account: str = "auto"
    background: bool = False
    show_targets: bool = True
    look: bool = False
    private_apps: tuple[str, ...] = ()
    private_sites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Accounts:
    claude: bool
    chatgpt: bool
    key: bool


@dataclass(frozen=True)
class Changes:
    language: str | None = None
    activation: str | None = None
    hold_key: str | None = None
    cloud: str | None = None
    account: str | None = None
    background: bool | None = None
    show_targets: bool | None = None
    look: bool | None = None


@dataclass(frozen=True)
class Hello:
    client: str
    client_version: str


@dataclass(frozen=True)
class Start:
    pass


@dataclass(frozen=True)
class Stop:
    pass


@dataclass(frozen=True)
class Cancel:
    pass


@dataclass(frozen=True)
class Say:
    text: str
    lang: str | None = None


@dataclass(frozen=True)
class SettingsSet:
    changes: Changes


@dataclass(frozen=True)
class ConfirmReply:
    id: str
    accept: bool


@dataclass(frozen=True)
class PermissionsCheck:
    pass


@dataclass(frozen=True)
class Quit:
    pass


@dataclass(frozen=True)
class PrivacyAdd:
    kind: str
    value: str


@dataclass(frozen=True)
class PrivacyRemove:
    kind: str
    value: str


@dataclass(frozen=True)
class HistoryClear:
    pass


@dataclass(frozen=True)
class ProfileReload:
    pass


@dataclass(frozen=True)
class Ready:
    core_version: str
    settings: Settings
    languages: tuple[str, ...]
    accounts: Accounts


@dataclass(frozen=True)
class Background:
    app: str


@dataclass(frozen=True)
class State:
    value: str
    private: bool | None = None
    background: Background | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    lang: str
    final: bool


@dataclass(frozen=True)
class Action:
    line: str
    status: str
    description: str | None = None
    app: str | None = None
    step: int | None = None
    of: int | None = None
    count: int | None = None


@dataclass(frozen=True)
class Answer:
    text: str
    lang: str


@dataclass(frozen=True)
class ConfirmRequest:
    id: str
    question: str
    risk: str
    timeout_s: float
    detail: str | None = None


@dataclass(frozen=True)
class ConfirmClosed:
    id: str
    reason: str


@dataclass(frozen=True)
class Overlay:
    op: str
    frame: tuple[float, ...] | None = None
    label: str = ""
    ms: float | None = None
    shape: str = ""
    text: str = ""


@dataclass(frozen=True)
class Download:
    name: str
    done: int
    total: int


@dataclass(frozen=True)
class Permissions:
    accessibility: str
    microphone: str
    screen_recording: str
    automation: str


@dataclass(frozen=True)
class SettingsChanged:
    settings: Settings


@dataclass(frozen=True)
class Warning:
    message: str


@dataclass(frozen=True)
class Error:
    message: str
    fatal: bool


@dataclass(frozen=True)
class Bye:
    pass


@dataclass(frozen=True)
class HistoryCleared:
    entries: int


@dataclass(frozen=True)
class Level:
    value: float


@dataclass(frozen=True)
class Looked:
    app: str
    surface: bool


# name -> (dataclass, ((field, kind, required, choices), ...)); "kind" is a simple type or "object"
# with the shape to recurse into. `overlay` is validated on its own because its fields follow `op`.
_SHAPES: dict[str, tuple] = {
    "hello": (Hello, (("client", "string", True, ()), ("client_version", "string", True, ()))),
    "start": (Start, ()),
    "stop": (Stop, ()),
    "cancel": (Cancel, ()),
    "say": (Say, (("text", "string", True, ()), ("lang", "string", False, ()))),
    "settings_set": (SettingsSet, (("changes", "object", True, ("changes",)),)),
    "confirm_reply": (ConfirmReply, (("id", "string", True, ()), ("accept", "boolean", True, ()))),
    "permissions_check": (PermissionsCheck, ()),
    "privacy_add": (PrivacyAdd, (("kind", "enum", True, PRIVACY_KINDS), ("value", "string", True, ()))),
    "privacy_remove": (PrivacyRemove, (("kind", "enum", True, PRIVACY_KINDS), ("value", "string", True, ()))),
    "history_clear": (HistoryClear, ()),
    "profile_reload": (ProfileReload, ()),
    "quit": (Quit, ()),
    "ready": (Ready, (("core_version", "string", True, ()),
                      ("settings", "object", True, ("settings_values",)),
                      ("languages", "languages", True, ()),
                      ("accounts", "object", True, ("accounts",)))),
    "state": (State, (("value", "enum", True, STATES), ("private", "boolean", False, ()),
                      ("background", "object", False, ("background",)))),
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
    "warning": (Warning, (("message", "string", True, ()),)),
    "error": (Error, (("message", "string", True, ()), ("fatal", "boolean", True, ()))),
    "bye": (Bye, ()),
    "history_cleared": (HistoryCleared, (("entries", "integer", True, ()),)),
    "level": (Level, (("value", "unit", True, ()),)),
    "looked": (Looked, (("app", "string", True, ()), ("surface", "boolean", True, ()))),
    "settings_values": (Settings, (("language", "string", True, ()),
                                   ("activation", "enum", True, ACTIVATION_MODES),
                                   ("hold_key", "string", True, ()),
                                   ("cloud", "enum", True, CLOUD_VALUES),
                                   ("account", "enum", True, ACCOUNT_VALUES),
                                   ("background", "boolean", False, ()),
                                   ("show_targets", "boolean", False, ()),
                                   ("look", "boolean", False, ()),
                                   ("private_apps", "strings", False, ()),
                                   ("private_sites", "strings", False, ()))),
    "accounts": (Accounts, (("claude", "boolean", True, ()), ("chatgpt", "boolean", True, ()),
                            ("key", "boolean", True, ()))),
    "background": (Background, (("app", "string", True, ()),)),
    "changes": (Changes, (("language", "string", False, ()),
                          ("activation", "enum", False, ACTIVATION_MODES),
                          ("hold_key", "string", False, ()),
                          ("cloud", "enum", False, CLOUD_VALUES),
                          ("account", "enum", False, ACCOUNT_VALUES),
                          ("background", "boolean", False, ()),
                          ("show_targets", "boolean", False, ()),
                          ("look", "boolean", False, ()))),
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
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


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
        return _enum(value, choices, where)
    if kind == "object":
        return _decode_object(value, choices[0], where)
    return _SIMPLE[kind](value, where)


def _write(kind: str, value: object, choices: tuple, where: str) -> object:
    if kind == "object":
        return _encode_fields(value, _SHAPES[choices[0]][1])
    return _SIMPLE[kind](value, where)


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
    if len(text.encode("utf-8")) > MAX_RECORD_BYTES:
        raise WireError(f"a record is at most {MAX_RECORD_BYTES} bytes")
    try:
        raw = json.loads(text)
    except ValueError as error:
        raise WireError(f"the line is not JSON ({error})") from error
    if not isinstance(raw, dict):
        raise WireError("a record is one JSON object")
    return raw


def _string(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise WireError(f"{where} must be a string")
    return value


def _boolean(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise WireError(f"{where} must be a boolean")
    return value


def _integer(value: object, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise WireError(f"{where} must be an integer")
    return value


def _positive_integer(value: object, where: str) -> int:
    number = _integer(value, where)
    if number < 1:
        raise WireError(f"{where} must be positive")

    return number


def _number(value: object, where: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise WireError(f"{where} must be a number")
    return float(value)


def _enum(value: object, choices: tuple, where: str) -> str:
    text = _string(value, where)
    if text not in choices:
        raise WireError(f"{where} must be one of {', '.join(choices)}")
    return text


def _unit(value: object, where: str) -> float:
    number = _number(value, where)
    if not 0.0 <= number <= 1.0:
        raise WireError(f"{where} must be between 0 and 1")
    return number


def _strings(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not all(isinstance(entry, str) for entry in value):
        raise WireError(f"{where} must be a list of strings")
    return tuple(value)


def _frame(value: object, where: str) -> tuple[float, ...]:
    if not isinstance(value, list) or len(value) != 4 or not all(_is_number(entry) for entry in value):
        raise WireError(f"{where} must be four numbers")
    return tuple(float(entry) for entry in value)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


_SIMPLE = {"string": _string, "boolean": _boolean, "integer": _integer, "number": _number,
           "positive_integer": _positive_integer,
           "languages": _strings, "strings": _strings, "unit": _unit, "enum": _string}


def _decode_overlay(raw: dict) -> Overlay:
    op = _enum(raw.get("op"), OVERLAY_OPS, "overlay.op")
    if op == "clear":
        return Overlay(op="clear")
    if op == "note":
        return _decode_note(raw)
    frame = _frame(raw.get("frame"), "overlay.frame")
    label = "" if "label" not in raw else _string(raw["label"], "overlay.label")
    if op == "draw":
        shape = _string(raw.get("shape"), "overlay.shape")
        if shape not in DRAW_SHAPES:
            shape = "box"
        return Overlay(op="draw", frame=frame, label=label, shape=shape, ms=_optional_ms(raw))
    ms = 1200.0 if "ms" not in raw else _number(raw["ms"], "overlay.ms")
    return Overlay(op="ring", frame=frame, label=label, ms=ms)


def _decode_note(raw: dict) -> Overlay:
    text = _string(raw.get("text"), "overlay.text")
    frame = _frame(raw["frame"], "overlay.frame") if "frame" in raw else None
    return Overlay(op="note", frame=frame, text=text, ms=_optional_ms(raw))


def _optional_ms(raw: dict) -> float | None:
    return None if "ms" not in raw else _number(raw["ms"], "overlay.ms")


def _encode_overlay(record: Overlay) -> dict:
    payload = {"v": PROTOCOL_VERSION, "type": "overlay", "op": record.op}
    if record.op == "ring":
        payload.update(frame=list(record.frame), label=record.label,
                       ms=1200.0 if record.ms is None else record.ms)
    elif record.op == "draw":
        payload.update(shape=record.shape, frame=list(record.frame), label=record.label)
        _write_optional_ms(payload, record.ms)
    elif record.op == "note":
        payload["text"] = record.text
        if record.frame is not None:
            payload["frame"] = list(record.frame)
        _write_optional_ms(payload, record.ms)
    return payload


def _write_optional_ms(payload: dict, ms: float | None) -> None:
    if ms is not None:
        payload["ms"] = ms
