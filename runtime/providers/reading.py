from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..intelligence.catalog import is_valid_model_id
from . import spec
from .schema import DEFAULT_LIMIT_FIELD, LIMIT_FIELDS, WIRES, VISION_VALUES, Quirk, Thinking, Vendor

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "providers.yaml"
CLOUD_KEY_ENV_ERROR = "a cloud vendor needs a key name"
LOCAL_BASE_URL_ERROR = "a local vendor needs a base_url"
LONGEST_SILENCE_IN_SECONDS = 120
_KEY_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9_]*\Z")
_ENTRY_FIELDS = frozenset({"account", "base_url", "key_env", "cloud", "default_model", "wire",
                           "models_path", "vision", "silence_s", "grammar", "limit_field", "without_thought"})
_QUIRK_FIELDS = frozenset({"prefixes", "rejects_temperature", "rejects_disabled_reasoning",
                           "minimum_max_tokens", "cache_system", "caches_unasked", "thinking",
                           "points_in_thousandths"})
_QUIRK_REQUIRED = frozenset({"prefixes", "rejects_temperature", "rejects_disabled_reasoning",
                             "minimum_max_tokens"})
_NO_THOUGHT_FIELDS = frozenset({"reasoning_effort", "chat_template_kwargs"})
_ROOT_FIELDS = frozenset({"providers", "quirks"})

_LOADED: tuple[tuple[Vendor, ...], tuple[Quirk, ...]] | None = None


def read() -> tuple[tuple[Vendor, ...], tuple[Quirk, ...]]:
    """The vendors and request-option rules of data/providers.yaml, parsed once.

    Raises:
        ValueError: When a field, a name or a value is not one this project knows.
    """
    global _LOADED
    if _LOADED is None:
        payload = yaml.safe_load(DATA_PATH.read_text(encoding="utf-8"))
        _LOADED = parse(payload)

    return _LOADED


def parse(payload: object) -> tuple[tuple[Vendor, ...], tuple[Quirk, ...]]:
    """Validate a decoded providers table.

    Raises:
        ValueError: When a field, a name or a value is not one this project knows.
    """
    if not isinstance(payload, dict) or set(payload) != _ROOT_FIELDS:
        raise ValueError("providers.yaml must hold exactly the vendors and quirks tables")

    parsed_vendors = _parse_vendors(payload["providers"])
    _require_unique(parsed_vendors)

    return parsed_vendors, _parse_quirks(payload["quirks"])


def _parse_vendors(raw: object) -> tuple[Vendor, ...]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("providers.yaml must list at least one vendor")

    return tuple(_parse_vendor(name, entry) for name, entry in raw.items())


def _parse_vendor(name: object, entry: object) -> Vendor:
    if not isinstance(name, str) or not spec.VENDOR_PATTERN.fullmatch(name):
        raise ValueError(f"invalid vendor name {name!r}")
    if not isinstance(entry, dict) or not set(entry) <= _ENTRY_FIELDS:
        raise ValueError(f"vendor {name!r} has fields this project does not know")

    cloud = _parse_boolean(entry.get("cloud"), name)
    account = entry.get("account", name)
    if not isinstance(account, str) or not spec.VENDOR_PATTERN.fullmatch(account):
        raise ValueError(f"vendor {name!r} has an invalid account name")

    return Vendor(
        name=name,
        account=account,
        base_url=_parse_base_url(entry.get("base_url"), name, cloud),
        key_env=_parse_key_env(entry.get("key_env"), name, cloud),
        cloud=cloud,
        default_model=_parse_default_model(entry.get("default_model"), name),
        wire=_parse_wire(entry.get("wire"), name),
        models_path=_parse_models_path(entry.get("models_path"), name),
        vision=_parse_vision(entry.get("vision"), name),
        silence_in_seconds=_parse_silence(entry.get("silence_s"), name),
        takes_grammar=_parse_boolean(entry.get("grammar", False), name),
        limit_field=_parse_limit_field(entry.get("limit_field", DEFAULT_LIMIT_FIELD), name),
        without_thought=_parse_without_thought(entry.get("without_thought", {}), name),
    )


def _parse_boolean(raw: object, name: object) -> bool:
    if type(raw) is not bool:
        raise ValueError(f"vendor {name!r} must say true or false")

    return raw


def _parse_key_env(raw: object, name: str, cloud: bool) -> str | None:
    if raw is None:
        if cloud:
            raise ValueError(f"vendor {name!r}: {CLOUD_KEY_ENV_ERROR}")
        return None
    if not isinstance(raw, str) or not _KEY_NAME_PATTERN.fullmatch(raw):
        raise ValueError(f"vendor {name!r} has an invalid key name")

    return raw


def _parse_base_url(raw: object, name: str, cloud: bool) -> str:
    if not isinstance(raw, str):
        raise ValueError(f"vendor {name!r} must have a base_url")
    if not raw:
        if not cloud:
            raise ValueError(f"vendor {name!r}: {LOCAL_BASE_URL_ERROR}")
        return ""
    if raw != raw.rstrip("/") or not raw.startswith(("http://", "https://")):
        raise ValueError(f"vendor {name!r} has an invalid base_url")

    return raw


def _parse_silence(raw: object, name: str) -> float | None:
    if raw is None:
        return None
    if type(raw) not in (int, float) or not 0 < raw <= LONGEST_SILENCE_IN_SECONDS:
        raise ValueError(f"vendor {name!r} has an invalid silence_s")

    return float(raw)


def _parse_default_model(raw: object, name: str) -> str:
    if raw is None or raw == "":
        return ""
    if not is_valid_model_id(raw):
        raise ValueError(f"vendor {name!r} has an invalid default model")

    return raw


def _parse_wire(raw: object, name: str) -> str:
    if raw not in WIRES:
        raise ValueError(f"vendor {name!r} has an unknown wire")

    return str(raw)


def _parse_limit_field(raw: object, name: str) -> str:
    if raw not in LIMIT_FIELDS:
        raise ValueError(f"vendor {name!r} has an unknown limit field")

    return str(raw)


def _parse_models_path(raw: object, name: str) -> str:
    if not isinstance(raw, str) or not raw.startswith("/") or raw != raw.rstrip("/"):
        raise ValueError(f"vendor {name!r} has an invalid models_path")

    return raw


def _parse_vision(raw: object, name: str) -> str:
    if raw is True:
        return "true"
    if raw is False:
        return "false"
    if raw not in VISION_VALUES:
        raise ValueError(f"vendor {name!r} must say vision true, false or unknown")

    return str(raw)


def _require_unique(parsed_vendors: tuple[Vendor, ...]) -> None:
    accounts_seen = [vendor.account for vendor in parsed_vendors]
    if len(set(accounts_seen)) != len(accounts_seen):
        raise ValueError("two vendors share an account name")

    keys_seen = [vendor.key_env for vendor in parsed_vendors if vendor.key_env is not None]
    if len(set(keys_seen)) != len(keys_seen):
        raise ValueError("two vendors share a key name")


def _parse_without_thought(raw: object, name: str) -> dict[str, object]:
    if not isinstance(raw, dict) or not set(raw) <= _NO_THOUGHT_FIELDS:
        raise ValueError(f"vendor {name!r} has no known way to answer without a thought")

    return raw


def _parse_quirks(raw: object) -> tuple[Quirk, ...]:
    if not isinstance(raw, dict):
        raise ValueError("providers.yaml must hold a quirks table")

    parsed: list[Quirk] = []
    for family, entry in raw.items():
        parsed.extend(_parse_quirk(family, entry))

    prefixes = [quirk.prefix for quirk in parsed]
    if len(set(prefixes)) != len(prefixes):
        raise ValueError("two quirks share a model prefix")

    return tuple(parsed)


def _parse_quirk(family: object, entry: object) -> list[Quirk]:
    if (not isinstance(family, str) or not isinstance(entry, dict)
            or not _QUIRK_REQUIRED <= set(entry) <= _QUIRK_FIELDS):
        raise ValueError("a quirk must have exactly its known fields")

    prefixes = entry["prefixes"]
    if not isinstance(prefixes, list) or not prefixes:
        raise ValueError(f"quirk {family!r} must list at least one prefix")
    if not all(isinstance(prefix, str) and prefix for prefix in prefixes):
        raise ValueError(f"quirk {family!r} has an invalid prefix")

    return [
        Quirk(
            prefix=prefix,
            rejects_temperature=_parse_boolean(entry["rejects_temperature"], family),
            rejects_disabled_reasoning=_parse_boolean(entry["rejects_disabled_reasoning"], family),
            minimum_max_tokens=_parse_minimum_max_tokens(entry["minimum_max_tokens"], family),
            cache_system=_parse_boolean(entry.get("cache_system", False), family),
            caches_unasked=_parse_boolean(entry.get("caches_unasked", False), family),
            thinking=Thinking(entry.get("thinking", Thinking.EFFORT.value)),
            points_in_thousandths=_parse_boolean(entry.get("points_in_thousandths", False), family),
        )
        for prefix in prefixes
    ]


def _parse_minimum_max_tokens(raw: object, family: str) -> int:
    if type(raw) is not int or raw < 0:
        raise ValueError(f"quirk {family!r} has an invalid minimum max tokens")

    return raw
