from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from .. import local_endpoint, secrets, support
from ..intelligence.catalog import is_valid_model_id
from . import registry
from .custom import CustomEndpoint, read_custom_endpoint
from .messages import ANTHROPIC_VERSION
from .schema import Vendor

TIMEOUT_IN_SECONDS = 3.0
CACHE_SECONDS = 24 * 60 * 60
CACHE_FILE = "models.json"


@dataclass(frozen=True)
class _CachedListing:
    models: tuple[str, ...] = ()
    is_stale: bool = False


_LOCK = threading.RLock()
_MEMORY: dict[tuple[str, str], _CachedListing] = {}


@dataclass(frozen=True)
class Listing:
    vendor: Vendor
    client: httpx.Client
    folder: Path | None = None
    api_key: str | None = None
    endpoint: CustomEndpoint | None = None


def default_folder() -> Path:
    """Freefall's own support folder, where a listing is kept for a day."""
    return Path(os.path.expanduser(support.APPLICATION_SUPPORT)) / support.FOLDER_NAME


def discover(listing: Listing) -> tuple[str, ...]:
    """List the vendor's model ids for its settings menu.

    A local server is asked fresh every time; a cloud vendor's listing comes from memory, from
    today's copy in the support folder, or from its own models path, in that order.

    Raises:
        ValueError: When the vendor answers with a failure or something that is not a listing.
    """
    if listing.vendor.is_local:
        return _fetch(listing)

    where = _folder(listing.folder)
    with _LOCK:
        known = remembered(listing.vendor.account, where)
        if known:
            return known

        models = _fetch(listing)
        _remember(listing.vendor.account, models, where)

        return models


def remembered(account: str, folder: Path | str | None = None) -> tuple[str, ...]:
    """The model ids listed for the account earlier today, from memory or the support folder."""
    with _LOCK:
        where = _folder(folder)
        if _is_local_account(account):
            return ()

        entry = _entry_for(account, where)
        if entry.is_stale:
            return ()

        return entry.models


def remembered_for_policy(account: str, folder: Path | str | None = None) -> tuple[str, ...]:
    """The model ids listed for the account today, even if a key change invalidated them."""
    with _LOCK:
        if _is_local_account(account):
            return ()

        return _entry_for(account, _folder(folder)).models


def forget(account: str, folder: Path | str | None = None) -> None:
    """Invalidate the account's listing so the next request asks the vendor with the current key."""
    with _LOCK:
        if folder is not None:
            _mark_stale(account, _folder(folder))
            return

        folders = {Path(stored) for name, stored in _MEMORY if name == account}
        folders.add(default_folder())
        for where in folders:
            _mark_stale(account, where)


def client_for(vendor: Vendor, factory: Callable[..., httpx.Client] = httpx.Client) -> httpx.Client:
    """The HTTP client for a vendor listing, ignoring proxies for a local server."""
    return local_endpoint.make_http_client(TIMEOUT_IN_SECONDS, not vendor.is_local, factory)


def _is_local_account(account: str) -> bool:
    vendor = registry.vendor_for(account)

    return vendor is not None and vendor.is_local


def _folder(folder: Path | str | None) -> Path:
    return Path(folder) if folder is not None else default_folder()


def _fetch(listing: Listing) -> tuple[str, ...]:
    url = _base_url(listing) + listing.vendor.models_path
    response = listing.client.get(url, headers=_headers(listing), timeout=TIMEOUT_IN_SECONDS)
    if response.status_code != 200:
        raise ValueError(f"the {listing.vendor.account} model listing failed with HTTP {response.status_code}")

    return _parse(response.json())


def _base_url(listing: Listing) -> str:
    if not listing.vendor.reads_endpoint_from_settings:
        return listing.vendor.base_url

    endpoint = listing.endpoint if listing.endpoint is not None else read_custom_endpoint()

    return endpoint.base_url


def _headers(listing: Listing) -> dict[str, str]:
    if listing.vendor.is_local:
        return {}

    key = listing.api_key if listing.api_key is not None else _stored_key(listing.vendor)
    if not key:
        return {}

    if listing.vendor.wire == "anthropic":
        return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}

    return {"Authorization": f"Bearer {key}"}


def _stored_key(vendor: Vendor) -> str | None:
    if vendor.key_env is None:
        return None

    return secrets.get(vendor.key_env)


def _entry_for(account: str, folder: Path) -> _CachedListing:
    key = (account, str(folder))
    if key not in _MEMORY:
        _MEMORY[key] = _read_cache(account, folder)

    return _MEMORY[key]


def _mark_stale(account: str, folder: Path) -> None:
    key = (account, str(folder))
    stored = _MEMORY.get(key)
    if stored is None:
        stored = _read_cache(account, folder)
    if stored.models:
        _MEMORY[key] = _CachedListing(stored.models, True)

    entries = _kept_entries(folder)
    entry = entries.get(account)
    if entry is None or entry.get("stale") is True:
        return

    entry["stale"] = True
    _write_entries(folder, entries)


def _parse(payload: object) -> tuple[str, ...]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("the model listing is not a list of models")

    models = [
        entry["id"] for entry in payload["data"]
        if isinstance(entry, dict) and is_valid_model_id(entry.get("id"))
    ]

    return tuple(dict.fromkeys(models))


def _read_cache(account: str, folder: Path) -> _CachedListing:
    entry = _read_entries(folder).get(account)
    if not isinstance(entry, dict):
        return _CachedListing()

    listed_at, models = entry.get("at"), entry.get("models")
    if not _is_fresh(listed_at) or not isinstance(models, list):
        return _CachedListing()

    valid = tuple(model for model in models if is_valid_model_id(model))

    return _CachedListing(valid, entry.get("stale") is True)


def _kept_entries(folder: Path) -> dict[str, dict[str, object]]:
    entries: dict[str, dict[str, object]] = {}
    for name, entry in _read_entries(folder).items():
        if not isinstance(entry, dict):
            continue
        listed_at, models = entry.get("at"), entry.get("models")
        if not _is_fresh(listed_at) or not isinstance(models, list):
            continue
        kept: dict[str, object] = {"at": listed_at, "models": list(models)}
        if entry.get("stale") is True:
            kept["stale"] = True
        entries[name] = kept

    return entries


def _write_entries(folder: Path, entries: dict[str, dict[str, object]]) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (CACHE_FILE + ".tmp")
        temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2, sort_keys=True),
                             encoding="utf-8")
        os.replace(temporary, folder / CACHE_FILE)
    except OSError:
        return


def _read_entries(folder: Path) -> dict[str, object]:
    try:
        with open(folder / CACHE_FILE, encoding="utf-8") as file:
            entries = json.load(file)
    except (OSError, ValueError):
        return {}

    return entries if isinstance(entries, dict) else {}


def _is_fresh(listed_at: object) -> bool:
    if isinstance(listed_at, bool) or not isinstance(listed_at, (int, float)):
        return False

    return 0 <= time.time() - listed_at <= CACHE_SECONDS


def _remember(account: str, models: tuple[str, ...], folder: Path | str | None) -> None:
    """Keep the listing for a day; a folder that cannot be written only costs a new request."""
    where = _folder(folder)
    entries = _kept_entries(where)
    entries[account] = {"at": time.time(), "models": list(models)}
    _MEMORY[(account, str(where))] = _CachedListing(models)
    _write_entries(where, entries)
