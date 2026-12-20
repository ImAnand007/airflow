from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..intelligence.catalog import is_valid_model_id
from . import spec
from .schema import WIRES, VISION_VALUES, Choice, Quirk, Vendor

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "providers.yaml"
CLOUD_KEY_ENV_ERROR = "a cloud vendor needs a key name"
LOCAL_BASE_URL_ERROR = "a local vendor needs a base_url"
_KEY_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9_]*\Z")
_ENTRY_FIELDS = frozenset({"account", "base_url", "key_env", "cloud", "default_model", "wire",
                           "models_path", "vision"})
_QUIRK_FIELDS = frozenset({"prefixes", "rejects_temperature", "rejects_disabled_reasoning",
                           "minimum_max_tokens"})
_ROOT_FIELDS = frozenset({"providers", "quirks"})

_LOADED: tuple[tuple[Vendor, ...], tuple[Quirk, ...]] | None = None


def vendors() -> tuple[Vendor, ...]:
    """Every vendor of data/providers.yaml, in file order."""
    return _load()[0]


def quirks() -> tuple[Quirk, ...]:
    """The request-option rules of data/providers.yaml, in file order."""
    return _load()[1]


def accounts() -> tuple[str, ...]:
    """The account name of every vendor, in file order."""
    return tuple(vendor.account for vendor in vendors())


def key_names() -> tuple[str, ...]:
    """Every key name the vendors read from the environment or Freefall's own storage."""
    return tuple(vendor.key_env for vendor in vendors() if vendor.key_env is not None)


def vendor_for(name: str) -> Vendor | None:
    """The vendor named by its vendor name or by its account name."""
    for vendor in vendors():
        if vendor.is_named(name):
            return vendor

    return None


def quirk_for(model: str) -> Quirk | None:
    """The first request-option rule whose prefix the model id starts with."""
    for quirk in quirks():
        if quirk.matches(model):
            return quirk

    return None


def choice(text: str) -> Choice:
    """The vendor and optional model an account name or `vendor:model` string asks for.

    Raises:
        ValueError: When the text is not a spec or names a vendor this project does not know.
    """
    wanted = spec.parse(text)
    vendor = vendor_for(wanted.vendor)
    if vendor is None:
        raise ValueError(f"unknown vendor {wanted.vendor!r}")

    return Choice(vendor, wanted.model)


def _load() -> tuple[tuple[Vendor, ...], tuple[Quirk, ...]]:
    global _LOADED
    if _LOADED is None:
        payload = yaml.safe_load(DATA_PATH.read_text(encoding="utf-8"))
        _LOADED = _parse(payload)

    return _LOADED


def _parse(payload: object) -> tuple[tuple[Vendor, ...], tuple[Quirk, ...]]:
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
    if not isinstance(family, str) or not isinstance(entry, dict) or set(entry) != _QUIRK_FIELDS:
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
        )
        for prefix in prefixes
    ]


def _parse_minimum_max_tokens(raw: object, family: str) -> int:
    if type(raw) is not int or raw < 0:
        raise ValueError(f"quirk {family!r} has an invalid minimum max tokens")

    return raw
