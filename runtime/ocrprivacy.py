from __future__ import annotations

from collections.abc import Sequence

from . import privacy
from .axtree import Snapshot


def is_private_page(snapshot: Snapshot) -> bool:
    """Whether the snapshot belongs to a private app or site."""
    app = snapshot.app or {}
    binding = snapshot.binding
    url = binding.url if binding is not None else ""

    return privacy.is_private(url, app.get("bundle_id"))


def has_sensitive_snapshot(snapshot: Snapshot) -> bool:
    """Whether the snapshot is private or already holds sensitive content."""
    return is_private_page(snapshot) or privacy.has_sensitive_content(snapshot)


def has_sensitive_reading(found: Sequence[tuple[str, list[float]]], snapshot: Snapshot) -> bool:
    """Whether the snapshot or the text read from its pixels is sensitive."""
    if has_sensitive_snapshot(snapshot):
        return True

    texts = _texts_in_reading_order(found)
    if not texts:
        return False

    readings = ["\n".join(texts), "".join(texts), _adjacent_fragments(texts)]

    return any(privacy.is_sensitive_text(reading) for reading in readings if reading)


def _texts_in_reading_order(found: Sequence[tuple[str, list[float]]]) -> list[str]:
    ordered = sorted(found, key=lambda entry: (entry[1][1], entry[1][0]))

    return [text for text, _ in ordered if text.strip()]


def _adjacent_fragments(texts: list[str]) -> str:
    return "\n".join(f"{left}{right}" for left, right in zip(texts, texts[1:]))
