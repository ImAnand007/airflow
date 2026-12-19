from __future__ import annotations

import re
import unicodedata
import urllib.parse
from collections.abc import Iterable

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_PATTERN = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})*")
_DEFAULT_SUBDOMAIN = "www."
_MAX_HOST_LENGTH = 253


def canonical_host(text: str) -> str:
    """The lowercase ASCII spelling of a host name, without a trailing root dot.

    Args:
        text: A host name, possibly in Unicode or with a trailing dot.

    Returns:
        The IDNA form of the host.

    Raises:
        ValueError: If the host is empty or has an invalid label.
    """
    candidate = text.strip()
    ascii_host = _canonical_ascii_host(candidate) if candidate.isascii() else _canonical_unicode_host(candidate)
    if len(ascii_host) > _MAX_HOST_LENGTH or not _HOST_PATTERN.fullmatch(ascii_host):
        raise ValueError("invalid host")

    return ascii_host


def _canonical_ascii_host(candidate: str) -> str:
    candidate = candidate[:-1] if candidate.endswith(".") else candidate
    if not candidate:
        raise ValueError("empty host")

    return candidate.lower()


def _canonical_unicode_host(candidate: str) -> str:
    candidate = unicodedata.normalize("NFC", candidate)
    candidate = candidate[:-1] if candidate.endswith(".") else candidate
    if not candidate:
        raise ValueError("empty host")

    try:
        return candidate.encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise ValueError("invalid host") from error


def canonical_url_host(url: str) -> str:
    """The canonical host name of a web address.

    Args:
        url: A URL, with or without a scheme, user info or port.

    Returns:
        The canonical host name.

    Raises:
        ValueError: If the address is malformed or has no valid host.
    """
    text = url.strip()
    if not text:
        raise ValueError("empty url")
    if "://" in text:
        address = text
    elif text.startswith("//"):
        address = "https:" + text
    else:
        address = "https://" + text
    try:
        parsed = urllib.parse.urlsplit(address)
        host = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError("malformed url") from error
    if not host or (port is not None and port <= 0):
        raise ValueError("url has no valid host")
    return canonical_host(host)


def match_key(host: str) -> str:
    """The canonical host used to compare private site entries, without a default www subdomain."""
    return canonical_host(host).removeprefix(_DEFAULT_SUBDOMAIN)


class DomainIndex:
    def __init__(self, domains: Iterable[str]) -> None:
        self._entries: dict[str, tuple[int, str]] = {}
        for rank, domain in enumerate(domains):
            try:
                suffix = match_key(domain)
            except ValueError:
                continue
            if suffix:
                self._entries.setdefault(suffix, (rank, domain))

    def find(self, host: str) -> str | None:
        """The first configured domain that equals or contains the host, or None."""
        target = match_key(host)
        best: tuple[int, str] | None = None
        for suffix in _host_suffixes(target):
            entry = self._entries.get(suffix)
            if entry is not None and (best is None or entry[0] < best[0]):
                best = entry
        return best[1] if best is not None else None

    def contains(self, host: str) -> bool:
        """Whether any indexed domain equals or contains the host."""
        return self.find(host) is not None


def _host_suffixes(host: str) -> tuple[str, ...]:
    labels = host.split(".")
    return tuple(".".join(labels[index:]) for index in range(len(labels)))


def matches_host(host: str, domains: Iterable[str]) -> bool:
    """Whether a host equals or is a subdomain of any valid domain in the list."""
    return _matches_match_key(match_key(host), domains)


def _matches_match_key(target: str, domains: Iterable[str]) -> bool:
    for domain in domains:
        try:
            suffix = match_key(domain)
        except ValueError:
            continue
        if suffix and (target == suffix or target.endswith("." + suffix)):
            return True
    return False


def is_private_url(url: str | None, domains: Iterable[str]) -> bool:
    """Whether a web address belongs to any of the private domains.

    An absent address is not private; a malformed one fails closed as private.
    """
    if not url:
        return False
    try:
        host = canonical_url_host(url)
    except ValueError:
        return True
    return _matches_match_key(host.removeprefix(_DEFAULT_SUBDOMAIN), domains)
