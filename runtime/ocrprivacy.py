from __future__ import annotations

import math
import re
from collections.abc import Sequence
from functools import cache

from . import lang, ocrrows, privacy
from .snapshot import Snapshot

_MAXIMUM_FRAGMENT_GAP = 16
_FRAGMENT_GAP = rf"[\W_]{{0,{_MAXIMUM_FRAGMENT_GAP}}}+"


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

    ordered = sorted(found, key=lambda entry: (entry[1][1], entry[1][0]))
    texts = _non_blank_texts(ordered)
    if not texts:
        return False

    if _has_sensitive_texts(texts):
        return True

    if len(texts) < 2:
        return False

    row_texts = ocrrows.row_aligned_texts(ordered)
    if row_texts is None:
        return False

    return _has_sensitive_texts(row_texts)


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

    if isinstance(value, float):
        return math.isfinite(value)

    try:
        converted = float(value)
    except OverflowError:
        return False

    return math.isfinite(converted)


def _non_blank_texts(ordered: Sequence[tuple[str, list[float]]]) -> list[str]:
    return [text for text, _ in ordered if text.strip()]


def _has_sensitive_texts(texts: list[str]) -> bool:
    joined = "\n".join(texts)
    readings = [joined, "".join(texts), _adjacent_fragments(texts)]
    if any(privacy.is_sensitive_text(reading) for reading in readings if reading):
        return True

    return _has_split_sensitive_phrase(joined)


def _adjacent_fragments(texts: list[str]) -> str:
    return "\n".join(f"{left}{right}" for left, right in zip(texts, texts[1:]))


def _has_split_sensitive_phrase(text: str) -> bool:
    folded = " ".join(lang.fold(text).split())

    return bool(_split_sensitive_pattern(lang.ROOT).search(folded))


@cache
def _split_sensitive_pattern(root: str | None = None) -> re.Pattern[str]:
    base = lang.ROOT if root is None else root
    alternatives = sorted(
        (_split_pattern_for_phrase(phrase) for phrase in privacy.picture_phrases(base)),
        key=len,
        reverse=True,
    )

    return re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)")


def _split_pattern_for_phrase(phrase: str) -> str:
    words = re.findall(r"\w+", phrase)
    if not words:
        raise ValueError("Invalid picture vocabulary")

    return _FRAGMENT_GAP.join(re.escape(letter) for letter in "".join(words))
