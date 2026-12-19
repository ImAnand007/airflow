from __future__ import annotations

import re
import urllib.parse
from functools import cache
from pathlib import Path

import yaml

from . import lang, preferences
from .axtree import Snapshot

_BUNDLE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
_SITE_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize(kind: str, value: str) -> str:
    """The stored form of an app bundle id or a site host, or ValueError for anything else."""
    text = (value or "").strip().lower()
    if kind == "app":
        if not _BUNDLE.fullmatch(text):
            raise ValueError("an app is a bundle id such as com.example.app")
        return text
    if kind == "site":
        if _is_host(text):
            return text
        raise ValueError("a site is a host name such as example.com")
    raise ValueError(f"kind must be app or site, not {kind!r}")


def matches(bundle_id: str | None, url: str | None) -> bool:
    """Whether the front app or page is one the user added to the never-to-the-cloud list."""
    preferences_now = preferences.current()
    if (bundle_id or "").lower() in preferences_now.private_apps:
        return True
    host = _host(url)
    return bool(host) and any(host == site or host.endswith("." + site) for site in preferences_now.private_sites)


def is_private(url: str | None, bundle_id: str | None) -> bool:
    """The built-in list of private places plus the user's own apps and sites."""
    from .fast import is_private as is_builtin_private
    return is_builtin_private(url, bundle_id) or matches(bundle_id, url)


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
    path = Path(lang.ROOT) / "data" / "picture.yaml"
    packs = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(packs, dict) or not {"en", "es"}.issubset(packs):
        raise ValueError("Missing picture vocabulary")

    phrases = set()
    for words in packs.values():
        if not isinstance(words, list) or not words or not all(
            isinstance(word, str) and word.strip() for word in words
        ):
            raise ValueError("Invalid picture vocabulary")
        phrases.update(re.escape(lang.fold(word)) for word in words)

    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(phrases)) + r")(?!\w)")


def targets_shown() -> bool:
    """Whether the glide and the ring over what is about to be touched are shown."""
    return preferences.show_targets(True)


def _host(url: str | None) -> str:
    if not url:
        return ""
    host = urllib.parse.urlparse(url if "://" in url else "https://" + url).hostname or ""
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def _is_host(text: str) -> bool:
    if not text or len(text) > 253 or "." not in text:
        return False
    return all(_SITE_LABEL.fullmatch(label) for label in text.split("."))
