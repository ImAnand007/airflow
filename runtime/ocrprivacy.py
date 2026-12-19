from __future__ import annotations

import math
from collections.abc import Sequence

from . import privacy
from .snapshot import Snapshot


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

    return has_sensitive_labels(found)


def has_sensitive_labels(found: Sequence[tuple[str, list[float]]]) -> bool:
    """Whether labels are malformed or hold sensitive text, including split fragments."""
    if not _has_valid_labels(found):
        return True

    texts = _texts_in_reading_order(found)
    if not texts:
        return False

    readings = ["\n".join(texts), "".join(texts), _adjacent_fragments(texts)]

    return any(privacy.is_sensitive_text(reading) for reading in readings if reading)


def has_readable_labels(found: Sequence[tuple[str, list[float]]]) -> bool:
    """Whether labels are well formed and at least one holds non-blank text."""
    if not _has_valid_labels(found):
        return False

    return any(text.strip() for text, _ in found)


def _has_valid_labels(found: object) -> bool:
    if not isinstance(found, Sequence) or isinstance(found, (str, bytes, bytearray)):
        return False

    return all(_is_valid_label(label) for label in found)


def _is_valid_label(label: object) -> bool:
    if not isinstance(label, (tuple, list)) or len(label) != 2:
        return False

    text, geometry = label

    return isinstance(text, str) and _is_valid_geometry(geometry)


def _is_valid_geometry(geometry: object) -> bool:
    if not isinstance(geometry, (list, tuple)) or len(geometry) != 4:
        return False

    return all(_is_finite_number(value) for value in geometry)


def _is_finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False

    if isinstance(value, int):
        return True

    return math.isfinite(value)


def _texts_in_reading_order(found: Sequence[tuple[str, list[float]]]) -> list[str]:
    ordered = sorted(found, key=lambda entry: (entry[1][1], entry[1][0]))

    return [text for text, _ in ordered if text.strip()]


def _adjacent_fragments(texts: list[str]) -> str:
    return "\n".join(f"{left}{right}" for left, right in zip(texts, texts[1:]))
