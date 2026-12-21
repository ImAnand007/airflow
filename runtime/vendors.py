from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

from . import wiretypes
from .providers import discovery
from .providers import registry

DISCOVERY_FAILURES = (ValueError, httpx.HTTPError)


def names() -> tuple[str, ...]:
    """Every account a client may name: the registry's accounts, then the two programs."""
    return tuple(dict.fromkeys((*registry.accounts(), *wiretypes.PROGRAM_ACCOUNTS)))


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
    """Whether an account value is a special, a program, or a registry account with an optional model."""
    if value in wiretypes.ACCOUNT_SPECIALS or value in wiretypes.PROGRAM_ACCOUNTS:
        return True
    try:
        registry.choice(value)
    except ValueError:
        return False

    return True


def store_key(record: wiretypes.KeySet, send: Callable[[object], object],
              storer: Callable[[str, str], bool] | None, refresh: Callable[[], wiretypes.Accounts]) -> None:
    """Keep one vendor's key; the value is never echoed, logged or reported back."""
    found = registry.vendor_for(record.vendor)
    if found is None or found.key_env is None or not _is_single_line(record.value):
        send(wiretypes.Error("the key was not stored", False))
        return

    put = storer if storer is not None else _store_in_keychain
    if not put(found.key_env, record.value):
        send(wiretypes.Error("the key was not stored", False))
        return

    discovery.forget(found.account)
    send(wiretypes.AccountsChanged(refresh()))


def invalidate_after_store(send: Callable[[object], object], service: object) -> Callable[[object], object]:
    """Retire the running connection under its lock before a successful key store reply is sent."""
    def reply(answer: object) -> object:
        connection = getattr(service, "connection", None)
        if connection is not None and isinstance(answer, wiretypes.AccountsChanged):
            with connection.lock:
                connection.invalidate()
        return send(answer)

    return reply


def list_models(record: wiretypes.ModelsList, send: Callable[[object], object],
                source: Callable[[str], tuple[str, ...]] | None = None,
                client: httpx.Client | None = None, folder: Path | None = None) -> None:
    """Answer with the model ids a vendor offers, in the menu's order."""
    if source is not None:
        ids = source(record.vendor)
    else:
        ids = model_ids(record.vendor, client=client, folder=folder)
    send(wiretypes.Models(record.vendor, tuple(ids)))


def key_environment(vendor: str) -> str | None:
    """The environment variable a vendor's key is stored under, or None for a vendor without one."""
    found = registry.vendor_for(vendor)

    return found.key_env if found is not None else None


def model_ids(vendor: str, client: httpx.Client | None = None,
              folder: Path | None = None) -> tuple[str, ...]:
    """The model ids a vendor lists, falling back to the shipped menu only for a cloud vendor."""
    found = registry.vendor_for(vendor)
    if found is None:
        return _menu_ids(vendor)

    owned = client is None
    chosen = discovery.client_for(found) if owned else client
    try:
        return discovery.discover(discovery.Listing(found, chosen, folder))
    except DISCOVERY_FAILURES:
        return () if found.is_local else _menu_ids(vendor)
    finally:
        if owned:
            chosen.close()


def _entry(name: str, available: dict[str, bool]) -> wiretypes.Vendor:
    found = registry.vendor_for(name)
    return wiretypes.Vendor(name=name, key_env=found.key_env if found is not None else None,
                            local=bool(found is not None and found.is_local), usable=available.get(name, False))


def _menu_ids(vendor: str) -> tuple[str, ...]:
    from .intelligence import catalog
    try:
        menu = catalog.read_catalog()
    except (OSError, ValueError):
        return ()

    return tuple(option.id for option in menu.get(vendor, ()))


def _store_in_keychain(variable: str, value: str) -> bool:
    from . import secrets
    return secrets.store(variable, value)


def _is_single_line(value: str) -> bool:
    return bool(value) and "\n" not in value and "\r" not in value
