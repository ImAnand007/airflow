from __future__ import annotations

import os
import re
from collections.abc import Collection
from functools import lru_cache

import yaml

from . import lang

_EDIT_LABELS_PATH = os.path.join(lang.ROOT, "data", "page_text.yaml")
_FOOTNOTE_LINE = re.compile(r"\s*(\[\[?\d+\]?\]\s*)+")
_HEADING_PREFIX = re.compile(r"^#{1,6}\s+")
_REFERENCE_MARK = re.compile(r"\[\[?(\d+)\]?\]")
_LINK = re.compile(r"\[([^\[\]\n]+)\]")
_SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([,.;:)])")
_REPEATED_SPACES = re.compile(r"[ \t]{2,}")


@lru_cache(maxsize=1)
def _edit_link_lines() -> frozenset[str]:
    with open(_EDIT_LABELS_PATH, encoding="utf-8") as stream:
        packs = yaml.safe_load(stream) or {}

    lines = [
        str(line)
        for pack in packs.values()
        if isinstance(pack, dict)
        for line in pack.get("edit_link_lines") or []
    ]

    return frozenset(lines)


def _is_skipped_line(line: str, edit_link_lines: Collection[str]) -> bool:
    return bool(_FOOTNOTE_LINE.fullmatch(line)) or line.strip() in edit_link_lines


def _format_line(line: str) -> str:
    line = _HEADING_PREFIX.sub("", line)
    line = _REFERENCE_MARK.sub("", line)
    line = _LINK.sub(r"\1", line)
    line = _SPACE_BEFORE_PUNCTUATION.sub(r"\1", line)

    return _REPEATED_SPACES.sub(" ", line).rstrip()


def format_page_text(text: str, edit_link_lines: Collection[str] | None = None) -> str:
    """Format a page's text as a person would paste it.

    Args:
        text: Page text from the reader, with its link, heading and reference marks.
        edit_link_lines: Lines to drop as edit links; the language data by default.

    Returns:
        The text without reader marks, extra spaces or empty edge lines.
    """
    ignored_lines = _edit_link_lines() if edit_link_lines is None else edit_link_lines
    lines: list[str] = []

    for line in text.split("\n"):
        if _is_skipped_line(line, ignored_lines):
            continue

        lines.append(_format_line(line))

    return "\n".join(lines).strip()
