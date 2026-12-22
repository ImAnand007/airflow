from __future__ import annotations

import ipaddress
import unicodedata
import urllib.parse
from collections.abc import Callable

import httpx

KEEPALIVE_EXPIRY_IN_SECONDS = 30.0
_SCHEMES = ("http", "https")
_AMBIGUOUS_CATEGORIES = ("Cc", "Cf", "Cs")
_LOCAL_ENDPOINT_ERROR = "the local brain endpoint must be a loopback http(s) URL without credentials"


def _has_ambiguous_characters(url: str) -> bool:
    for character in url:
        if character == "\\" or character.isspace():
            return True
        if unicodedata.category(character) in _AMBIGUOUS_CATEGORIES:
            return True
    return False


def _canonical_host(host: str) -> str:
    lowered = host.lower()
    if lowered.endswith("."):
        return lowered[:-1]
    return lowered


def _is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _has_trusted_authority(parts: urllib.parse.SplitResult, normalized_host: str) -> bool:
    host = _canonical_host(parts.hostname or "")
    if not host or _canonical_host(normalized_host) != host:
        return False
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return False
    if "%" in parts.netloc:
        return False
    return _is_loopback_host(host)


def is_trusted_local_endpoint(url: str) -> bool:
    """Whether a URL is an HTTP(S) loopback endpoint without credentials or ambiguity."""
    if not isinstance(url, str) or not url or _has_ambiguous_characters(url):
        return False

    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
        normalized = httpx.URL(url)
        normalized_host = normalized.host
    except (ValueError, httpx.InvalidURL):
        return False

    if parts.scheme not in _SCHEMES or normalized.scheme != parts.scheme or port == 0:
        return False

    return _has_trusted_authority(parts, normalized_host)


def local_base_url(endpoint: str, is_cloud: bool, error: Callable[[str], Exception] = ValueError) -> str:
    """Normalize a provider endpoint and refuse a non-loopback local endpoint.

    Args:
        endpoint: Configured provider base URL.
        is_cloud: Whether the provider may use a remote endpoint.
        error: Exception factory used to refuse an invalid local endpoint.

    Returns:
        The endpoint without a trailing slash.

    Raises:
        Exception: The injected error when a local endpoint is not trusted.
    """
    normalized = endpoint.rstrip("/")
    if is_cloud or is_trusted_local_endpoint(normalized):
        return normalized
    raise error(_LOCAL_ENDPOINT_ERROR)


def make_http_client(timeout: float | httpx.Timeout, is_cloud: bool,
                     client_factory: Callable[..., httpx.Client]) -> httpx.Client:
    """Build the planner HTTP client without environment proxies for local brains."""
    limits = httpx.Limits(keepalive_expiry=KEEPALIVE_EXPIRY_IN_SECONDS)
    if is_cloud:
        return client_factory(timeout=timeout, limits=limits)
    return client_factory(timeout=timeout, limits=limits, trust_env=False)
