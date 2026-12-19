from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import yaml

from . import hosts, lang, preferences
from .snapshot import Snapshot

_BUNDLE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def normalize(kind: str, value: str) -> str:
    """The stored form of an app bundle id or a site host, or ValueError for anything else."""
    text = (value or "").strip().lower()
    if kind == "app":
        if not _BUNDLE.fullmatch(text):
            raise ValueError("an app is a bundle id such as com.example.app")
        return text
    if kind == "site":
        return _normalized_site(text)
    raise ValueError(f"kind must be app or site, not {kind!r}")


def matches(bundle_id: str | None, url: str | None) -> bool:
    """Whether the front app or page is one the user added to the never-to-the-cloud list."""
    preferences_now = preferences.current()
    if (bundle_id or "").lower() in preferences_now.private_apps:
        return True
    return hosts.is_private_url(url, preferences_now.private_sites)


def is_private(url: str | None, bundle_id: str | None) -> bool:
    """The built-in list of private places plus the user's own apps and sites."""
    from .fast import is_private_host as is_builtin_private_host

    preferences_now = preferences.current()
    if (bundle_id or "").lower() in preferences_now.private_apps:
        return True

    if not url:
        return is_builtin_private_host(None, bundle_id)

    try:
        host = hosts.canonical_url_host(url)
    except ValueError:
        return True

    if is_builtin_private_host(host, bundle_id):
        return True
    if not preferences_now.private_sites:
        return False

    return hosts.matches_host(host, preferences_now.private_sites)


def is_private_site_host(host: str) -> bool:
    """Whether a canonical page host belongs to the built-in or user private sites."""
    from .fast import is_private_host as is_builtin_private_host

    if is_builtin_private_host(host, None):
        return True

    preferences_now = preferences.current()
    if not preferences_now.private_sites:
        return False

    return hosts.matches_host(host, preferences_now.private_sites)


def has_sensitive_content(snap: Snapshot) -> bool:
    """Check protected controls and visible text in every supported language."""
    from .risklabels import is_protected

    if any(is_protected(element) for element in snap.elements):
        return True

    fields = (text for element in snap.elements for text in (element.label, element.value))
    return is_sensitive_text("\n".join((snap.window, *snap.texts, *fields)))


def is_sensitive_text(text: str) -> bool:
    """Detect sensitive phrases and possible card numbers, including grouped digits."""
    folded = " ".join(lang.fold(text).split())
    return bool(_sensitive_pattern().search(folded) or re.search(r"(?:\d[\s-]*){13,19}", folded))


@cache
def _sensitive_pattern() -> re.Pattern[str]:
    phrases = {re.escape(phrase) for phrase in picture_phrases()}

    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(phrases)) + r")(?!\w)")


def picture_phrases(root: str | Path | None = None) -> tuple[str, ...]:
    """Load the validated picture vocabulary for every supported language."""
    base = Path(lang.ROOT if root is None else root)
    path = base / "data" / "picture.yaml"
    packs = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(packs, dict) or not {"en", "es"}.issubset(packs):
        raise ValueError("Missing picture vocabulary")

    phrases: set[str] = set()
    for words in packs.values():
        if not isinstance(words, list) or not words or not all(
            isinstance(word, str) and word.strip() for word in words
        ):
            raise ValueError("Invalid picture vocabulary")
        phrases.update(lang.fold(word) for word in words)

    return tuple(sorted(phrases))


def targets_shown() -> bool:
    """Whether the glide and the ring over what is about to be touched are shown."""
    return preferences.show_targets(True)


def _normalized_site(text: str) -> str:
    try:
        host = hosts.canonical_host(text)
    except ValueError as error:
        raise ValueError("a site is a host name such as example.com") from error
    if "." not in host:
        raise ValueError("a site is a host name such as example.com")
    return host
