from __future__ import annotations

import re
from urllib.parse import SplitResult, parse_qsl, quote, urlencode, urlsplit, urlunsplit

from . import privacy

_SCHEMES = ("http", "https")
_MAX_FRAGMENT_LENGTH = 40
_TOKEN = re.compile(r"^[A-Za-z0-9]{24,}$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
_JWT = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_TRACKING_EXACT = frozenset({"ref", "source", "fbclid", "gclid"})
_TRACKING_PREFIX = ("utm_", "ref_")
_WORD_SEPARATOR = re.compile(r"[^a-z0-9]+")
_SECRET_WORDS = frozenset({
    "auth", "authorization", "code", "credential", "credentials", "csrf", "jwt", "key",
    "nonce", "oauth", "otp", "pass", "passwd", "password", "pwd", "secret", "session",
    "sessionid", "sid", "sig", "signature", "sso", "state", "ticket", "token", "totp",
    "xsrf",
})
_SECRET_MARKERS = ("token", "secret", "password", "passwd", "session", "authorization",
                   "oauth", "credential", "signature", "nonce", "apikey", "accesskey",
                   "privatekey", "authkey", "jwt", "csrf", "xsrf", "otp", "totp")


def _is_tracking(name: str) -> bool:
    lowered = name.lower()
    return lowered in _TRACKING_EXACT or any(lowered.startswith(prefix) for prefix in _TRACKING_PREFIX)


def _is_secret_parameter(name: str) -> bool:
    lowered = name.strip().lower()
    words = tuple(word for word in _WORD_SEPARATOR.split(lowered) if word)
    if any(word in _SECRET_WORDS for word in words):
        return True
    compact = "".join(words)
    return any(marker in compact for marker in _SECRET_MARKERS)


def _is_token_value(value: str) -> bool:
    return bool(_TOKEN.fullmatch(value) or _UUID.fullmatch(value) or _JWT.fullmatch(value))


def _is_valid_authority(parts: SplitResult) -> bool:
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return False
    if parts.netloc.rsplit("@", 1)[-1].endswith(":"):
        return False
    try:
        port = parts.port
        host = parts.hostname
    except ValueError:
        return False
    if port is not None and not 1 <= port <= 65535:
        return False
    return bool(host)


def _has_sensitive_fragment(fragment: str) -> bool:
    if len(fragment) > _MAX_FRAGMENT_LENGTH:
        return True
    parameters = parse_qsl(fragment, keep_blank_values=True)
    return any(_is_secret_parameter(name) or _is_token_value(value) for name, value in parameters)


def _has_invalid_characters(url: str) -> bool:
    return any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in url)


def clean_url(url: str) -> str | None:
    """Return the replayable form of an HTTP(S) URL, or None when it must not be remembered."""
    if not isinstance(url, str) or not url or _has_invalid_characters(url):
        return None

    try:
        parts = urlsplit(url)
    except ValueError:
        return None

    if parts.scheme not in _SCHEMES or not _is_valid_authority(parts):
        return None
    if privacy.is_private(url, None) or _has_sensitive_fragment(parts.fragment):
        return None

    parameters = parse_qsl(parts.query, keep_blank_values=True)
    if any(_is_secret_parameter(name) for name, _ in parameters):
        return None

    kept = [(name, value) for name, value in parameters if not _is_tracking(name)]
    if any(_is_token_value(value) for _, value in kept):
        return None

    if len(kept) == len(parameters):
        return urlunsplit(parts)

    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       urlencode(kept, quote_via=quote), parts.fragment))


def is_private_url(url: str | None) -> bool:
    """Whether a URL belongs to a private site or is malformed, failing closed."""
    if not url:
        return False
    return clean_url(url) is None


def is_private_place(place: str, app: str = "") -> bool:
    """Whether a plan's place or app is private, including a private bundle or site."""
    place = (place or "").strip()
    app = (app or "").strip()
    if privacy.is_private(place or None, app or None):
        return True
    return bool(place) and privacy.is_private(None, place)


def is_replayable_url(url: str) -> bool:
    """Whether an open_url action can be stored and replayed exactly as written."""
    cleaned = clean_url(url)
    return cleaned is not None and cleaned == url
