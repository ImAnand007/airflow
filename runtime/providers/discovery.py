from __future__ import annotations

import hashlib
import json
import os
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

_MEMORY: dict[tuple[str, str], tuple[tuple[str, ...], str | None]] = {}
_STALE: set[tuple[str, str]] = set()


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

    fingerprint = _fingerprint(_listing_key(listing))
    where = _folder(listing.folder)
    if (listing.vendor.account, str(where)) not in _STALE:
        known = _remembered_listing(listing, fingerprint)
        if known:
            return known

    models = _fetch(listing)
    _remember(listing.vendor.account, models, where, fingerprint)

    return models


def remembered(account: str, folder: Path | str | None = None) -> tuple[str, ...]:
    """The model ids listed for the account earlier today, from memory or the support folder."""
    where = _folder(folder)
    if (account, str(where)) in _STALE or _is_local_account(account):
        return ()

    return _entry_for(account, where)[0]


def forget(account: str) -> None:
    """Forget the account's listing so the next request asks the vendor with the current key."""
    folders = {folder for name, folder in _MEMORY if name == account}
    folders.add(str(default_folder()))
    for folder in folders:
        _STALE.add((account, folder))
        _MEMORY.pop((account, folder), None)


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

    key = _listing_key(listing)
    if not key:
        return {}

    if listing.vendor.wire == "anthropic":
        return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}

    return {"Authorization": f"Bearer {key}"}


def _listing_key(listing: Listing) -> str | None:
    if listing.api_key is not None:
        return listing.api_key

    return _stored_key(listing.vendor)


def _stored_key(vendor: Vendor) -> str | None:
    if vendor.key_env is None:
        return None

    return secrets.get(vendor.key_env)


def _fingerprint(key: str | None) -> str | None:
    if not key:
        return None

    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _remembered_listing(listing: Listing, fingerprint: str | None) -> tuple[str, ...]:
    models, saved = _entry_for(listing.vendor.account, _folder(listing.folder))
    if saved != fingerprint:
        return ()

    return models


def _entry_for(account: str, folder: Path) -> tuple[tuple[str, ...], str | None]:
    key = (account, str(folder))
    if key not in _MEMORY:
        _MEMORY[key] = _read_entry(account, folder)

    return _MEMORY[key]


def _parse(payload: object) -> tuple[str, ...]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("the model listing is not a list of models")

    models = [
        entry["id"] for entry in payload["data"]
        if isinstance(entry, dict) and is_valid_model_id(entry.get("id"))
    ]

    return tuple(dict.fromkeys(models))


def _read_entry(account: str, folder: Path) -> tuple[tuple[str, ...], str | None]:
    entry = _read_entries(folder).get(account)
    if not isinstance(entry, dict):
        return ((), None)

    listed_at, models, fingerprint = entry.get("at"), entry.get("models"), entry.get("key")
    if not _is_fresh(listed_at) or not isinstance(models, list):
        return ((), None)

    valid = tuple(model for model in models if is_valid_model_id(model))

    return valid, fingerprint if isinstance(fingerprint, str) else None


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


def _remember(account: str, models: tuple[str, ...], folder: Path | str | None,
              fingerprint: str | None) -> None:
    """Keep the listing for a day; a folder that cannot be written only costs a new request."""
    where = _folder(folder)
    entries = {name: entry for name, entry in _read_entries(where).items()
               if isinstance(entry, dict) and _is_fresh(entry.get("at"))}
    entries[account] = {"at": time.time(), "key": fingerprint, "models": list(models)}
    _MEMORY[(account, str(where))] = (models, fingerprint)
    _STALE.discard((account, str(where)))
    try:
        where.mkdir(parents=True, exist_ok=True)
        temporary = where / (CACHE_FILE + ".tmp")
        temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2, sort_keys=True),
                             encoding="utf-8")
        os.replace(temporary, where / CACHE_FILE)
    except OSError:
        return
