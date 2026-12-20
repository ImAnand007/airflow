from __future__ import annotations

import os
from collections.abc import Callable

from . import wiretypes

PROVIDER_ALIASES = {"key": "openrouter"}
ACCOUNT_NAMES = {"openrouter": "key"}
TODAY_ACCOUNTS = ("claude", "chatgpt", "key", "gemini", "vercel")
DECLARED_FILE = os.path.join("data", "providers.yaml")
_NAMES: tuple[str, ...] | None = None


def names() -> tuple[str, ...]:
    """Every vendor an account may name: data/providers.yaml, else the planner and today's names."""
    global _NAMES
    if _NAMES is None:
        _NAMES = _declared_names() or _planner_names()
    return _NAMES


def catalogue(available: dict[str, bool]) -> tuple[wiretypes.Vendor, ...]:
    """One entry per vendor, carrying the key variable and whether the vendor runs on this Mac."""
    return tuple(_entry(name, available) for name in names())


def accounts() -> wiretypes.Accounts:
    """What the client is told about every account, reading the machine's availability once."""
    from . import providers
    available = providers.usable()
    return wiretypes.Accounts(claude=available.get("claude", False), chatgpt=available.get("chatgpt", False),
                              key=available.get("key", False), vendors=catalogue(available))


def is_account(value: str) -> bool:
    """Whether an account value is a special, a vendor, or `vendor:model` with a known vendor."""
    if value in wiretypes.ACCOUNT_SPECIALS or value in names():
        return True
    vendor, separator, model = value.partition(":")
    return bool(separator) and vendor in names() and model == model.strip() and _is_single_line(model)


def store_key(record: wiretypes.KeySet, send: Callable[[object], object],
              storer: Callable[[str, str], bool] | None, refresh: Callable[[], wiretypes.Accounts]) -> None:
    """Keep one vendor's key; the value is never echoed, logged or reported back."""
    variable = key_environment(record.vendor)
    if variable is None or not _is_single_line(record.value):
        send(wiretypes.Error("the key was not stored", False))
        return
    put = storer if storer is not None else _store_in_keychain
    if not put(variable, record.value):
        send(wiretypes.Error("the key was not stored", False))
        return
    send(wiretypes.AccountsChanged(refresh()))


def list_models(record: wiretypes.ModelsList, send: Callable[[object], object],
                source: Callable[[str], tuple[str, ...]] | None = None) -> None:
    """Answer with the model ids a vendor offers, in the menu's order."""
    finder = model_ids if source is None else source
    send(wiretypes.Models(record.vendor, tuple(finder(record.vendor))))


def key_environment(vendor: str) -> str | None:
    """The environment variable a vendor's key is stored under, or None for a vendor without one."""
    if vendor not in names():
        return None
    spec = _planner_spec(vendor)
    return spec["key_env"] if spec else None


def model_ids(vendor: str) -> tuple[str, ...]:
    """The model menu ids for a vendor, or nothing when the menu does not list it."""
    from .intelligence import catalog
    try:
        menu = catalog.read_catalog()
    except (OSError, ValueError):
        return ()
    return tuple(option.id for option in menu.get(vendor, ()))


def _entry(name: str, available: dict[str, bool]) -> wiretypes.Vendor:
    spec = _planner_spec(name)
    return wiretypes.Vendor(name=name, key_env=spec["key_env"] if spec else None,
                            local=bool(spec) and not spec["cloud"], usable=available.get(name, False))


def _planner_spec(name: str) -> dict | None:
    from .planner import PROVIDERS
    return PROVIDERS.get(name) or PROVIDERS.get(PROVIDER_ALIASES.get(name, ""))


def _planner_names() -> tuple[str, ...]:
    from .planner import PROVIDERS
    translated = (ACCOUNT_NAMES.get(name, name) for name in PROVIDERS)
    return tuple(dict.fromkeys([*translated, *TODAY_ACCOUNTS]))


def _declared_names() -> tuple[str, ...]:
    declared = _read_declared()
    vendors = declared.get("vendors") if isinstance(declared, dict) else None
    if not isinstance(vendors, dict):
        return ()
    return tuple(str(name) for name in vendors)


def _read_declared() -> object:
    try:
        import yaml
        from .axtree import ROOT
        with open(os.path.join(ROOT, DECLARED_FILE), encoding="utf-8") as file:
            return yaml.safe_load(file)
    except (OSError, ValueError, ImportError):
        return None


def _store_in_keychain(variable: str, value: str) -> bool:
    from . import secrets
    return secrets.store(variable, value)


def _is_single_line(value: str) -> bool:
    return bool(value) and "\n" not in value and "\r" not in value
