from __future__ import annotations

import os
import threading
import urllib.parse
from collections.abc import Callable
from functools import cache

import yaml

from . import hosts
from . import lang as L

_SITE_HOST_TABLES = (
    "site_search", "site_result_path", "site_result_links", "site_result_skip",
    "site_player_keys", "site_player_states", "site_people", "site_handle", "site_sort",
)
_CFG: dict | None = None
_CONFIGURATION_LOCK = threading.Lock()


def config(loader: Callable[[], dict] | None = None, platform: str | None = None) -> dict:
    """data/fast.yaml plus the site catalogue, indexes and search roots, read once.

    Args:
        loader: Overrides reading the files, for tests.
        platform: Overrides the running platform, for a platform's overlay, for tests.
    """
    global _CFG
    if platform is not None:
        return _read_configuration(platform) if loader is None else loader()

    configuration = _CFG
    if configuration is not None:
        return configuration

    with _CONFIGURATION_LOCK:
        active = _CFG
        if active is None:
            active = _read_configuration() if loader is None else loader()
            _CFG = active
        return active


def _read_configuration(platform: str | None = None) -> dict:
    from .host import platformdata

    with open(os.path.join(L.ROOT, "data", "fast.yaml"), encoding="utf-8") as f:
        configuration = yaml.safe_load(f) or {}
    configuration = platformdata.merge_with_overlay(configuration, "fast", platform)
    _prepare_configuration(configuration)
    return configuration


def reset_configuration() -> None:
    """Clear the loaded configuration so the next call reads it again."""
    global _CFG
    with _CONFIGURATION_LOCK:
        _CFG = None


def _prepare_configuration(cfg: dict) -> None:
    cfg["sites"] = {L.fold(str(k)): str(v) for k, v in (cfg.get("sites") or {}).items()}
    # host -> (results URL with {q}, how {q} is encoded)
    cfg["site_search"] = {str(k).lower(): (str(v), "dashes" if "listado." in str(v) else "plus")
                          for k, v in (cfg.get("site_search") or {}).items()}
    cfg["private_hosts"] = {hosts.match_key(str(h)) for h in (cfg.get("private_host_suffixes") or [])}
    cfg["private_bundles"] = {str(b).lower() for b in (cfg.get("private_bundles") or [])}
    _load_catalogue(cfg)
    cfg["private_host_index"] = hosts.DomainIndex(cfg["private_hosts"])
    cfg["host_indexes"] = {
        name: hosts.DomainIndex((cfg.get(name) or {}).keys())
        for name in _SITE_HOST_TABLES
    }
    cfg["browser_apps"] = {L.fold(str(n)) for n in (cfg.get("browser_apps") or [])}
    # The host of every known site, so a dictated domain ("youtube punto com") finds its URL.
    site_hosts: dict[str, str] = {}
    for url in cfg["sites"].values():
        host = _url_host(url)
        if not host:
            continue
        for name in (host, hosts.match_key(host)):
            site_hosts.setdefault(name, url)
    cfg["host_sites"] = site_hosts

    roots: dict[str, list[tuple[tuple[str, ...], str, int]]] = {}
    rank = 0
    for name, url in cfg["sites"].items():
        if not _is_search_root(url, cfg):
            continue
        parts = tuple(name.split())
        if not parts:
            continue
        roots.setdefault(parts[0], []).append((parts, url, rank))
        rank += 1

    cfg["search_roots"] = roots


@cache
def entries() -> tuple[dict, ...]:
    """Read the bundled site catalogue once for routing and speech vocabulary."""
    path = os.path.join(L.ROOT, "data", "sites.yaml")
    if not os.path.exists(path):
        return ()

    with open(path, encoding="utf-8") as stream:
        return tuple(yaml.load(stream, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or [])


def _load_catalogue(cfg: dict) -> None:
    """data/sites.yaml: a few hundred sites by the names people say, each with its home page and,
    where it was checked, its search-results URL. What data/fast.yaml already names keeps its
    own entry."""
    for e in entries():
        url = str(e.get("url") or "")
        if not url.startswith("https://"):
            continue
        host = hosts.match_key(hosts.canonical_url_host(url))
        if e.get("private"):
            cfg["private_hosts"].add(host)
        for names in (e.get("names") or {}).values():
            for name in names or []:
                cfg["sites"].setdefault(L.fold(str(name)), url)
        if e.get("search"):
            cfg["site_search"].setdefault(host, (str(e["search"]), str(e.get("search_style") or "plus")))
        if e.get("result_path"):
            cfg.setdefault("site_result_path", {})[host] = str(e["result_path"])
        if isinstance(e.get("player_states"), dict):
            states = {str(k): [str(x) for x in v] for k, v in e["player_states"].items()}
            cfg.setdefault("site_player_states", {})[host] = states
        if e.get("result_links"):
            cfg.setdefault("site_result_links", {})[host] = str(e["result_links"])
        if e.get("result_skip"):
            cfg.setdefault("site_result_skip", {})[host] = [str(x) for x in e["result_skip"]]
        if isinstance(e.get("player_keys"), dict):
            cfg.setdefault("site_player_keys", {})[host] = {str(k): str(v) for k, v in e["player_keys"].items()}
        style = str(e.get("search_style") or "plus")
        for field in ("people", "handle"):
            if e.get(field):
                cfg.setdefault("site_" + field, {})[host] = (str(e[field]), style)
        if isinstance(e.get("sort"), dict):
            cfg.setdefault("site_sort", {})[host] = e["sort"]


def _url_host(url: str | None) -> str:
    """The canonical host of a web address, or "" when it is missing or malformed."""
    if not url:
        return ""

    try:
        return hosts.canonical_url_host(url)
    except ValueError:
        return ""


def _domain_match(host: str, table_name: str, configuration: dict | None = None) -> str | None:
    active = config() if configuration is None else configuration
    index = active["host_indexes"].get(table_name)
    if index is None:
        return None

    return index.find(host)


def is_private_host(host: str | None, bundle_id: str | None, platform: str | None = None) -> bool:
    """Whether a canonical page host or bundle belongs to the built-in private places."""
    return _is_private_host_with_configuration(host, bundle_id, config(platform=platform))


def _is_private_host_with_configuration(
    host: str | None,
    bundle_id: str | None,
    configuration: dict,
) -> bool:
    if (bundle_id or "").lower() in configuration["private_bundles"]:
        return True

    return host is not None and configuration["private_host_index"].contains(host)


def is_private(url: str | None, bundle_id: str | None, platform: str | None = None) -> bool:
    """Whether what is in front belongs to the person (a bank, a government site, mail, messages,
    a terminal): its content stays on the Mac even when the cloud model is allowed."""
    return _is_private_with_configuration(url, bundle_id, config(platform=platform))


def _is_private_with_configuration(
    url: str | None,
    bundle_id: str | None,
    configuration: dict,
) -> bool:
    if not url:
        return _is_private_host_with_configuration(None, bundle_id, configuration)

    try:
        host = hosts.canonical_url_host(url)
    except ValueError:
        return True

    return _is_private_host_with_configuration(host, bundle_id, configuration)


def _is_search_root(url: str | None, configuration: dict | None = None) -> bool:
    """Whether this root site has its own search results page."""
    active = config() if configuration is None else configuration
    if not url or _is_private_with_configuration(url, None, active):
        return False
    if urllib.parse.urlparse(url).path not in ("", "/"):
        return False

    host = _url_host(url)
    if not host:
        return False

    return _domain_match(host, "site_search", active) is not None
