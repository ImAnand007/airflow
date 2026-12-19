from __future__ import annotations

import re
import unicodedata
import urllib.parse
from collections.abc import Iterable

_SITE_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_DEFAULT_SUBDOMAIN = "www."


def canonical_host(text: str) -> str:
    """The lowercase ASCII spelling of a host name, without a trailing root dot.

    Args:
        text: A host name, possibly in Unicode or with a trailing dot.

    Returns:
        The IDNA form of the host.

    Raises:
        ValueError: If the host is empty or has an invalid label.
    """
    candidate = unicodedata.normalize("NFC", text.strip())
    if candidate.endswith("."):
        candidate = candidate[:-1]
    if not candidate:
        raise ValueError("empty host")
    try:
        ascii_host = candidate.encode("idna").decode("ascii").lower()
    except UnicodeError as error:
        raise ValueError("invalid host") from error
    if len(ascii_host) > 253 or not all(_SITE_LABEL.fullmatch(label) for label in ascii_host.split(".")):
        raise ValueError("invalid host")
    return ascii_host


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


def matches_host(host: str, domains: Iterable[str]) -> bool:
    """Whether a host equals or is a subdomain of any valid domain in the list."""
    target = match_key(host)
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
    return matches_host(host, domains)
