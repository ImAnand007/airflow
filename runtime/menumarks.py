from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import lang
from .host.menubar import Reader, status_items
from .routing import Request, Target
from .snapshot import Element, Snapshot


@dataclass(frozen=True)
class Vocabulary:
    pattern: re.Pattern[str]
    names: dict[str, str]
    missing: str


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", lang.fold(text)))


@lru_cache(maxsize=1)
def _packs() -> dict[str, Vocabulary]:
    with (Path(lang.ROOT) / "data" / "menumarks.yaml").open(encoding="utf-8") as stream:
        source = yaml.safe_load(stream)

    packs = {}
    for code, data in source.items():
        names = {_normalize(name): key for key, names in data["items"].items() for name in names}
        packs[code] = Vocabulary(re.compile(data["request"]), names, data["missing"])
    return packs


def request(words: str, code: str) -> Request | None:
    """Recognize a complete request for a mark on a system indicator."""
    pack = _packs().get(code)
    match = pack.pattern.fullmatch(words) if pack else None
    if not match:
        return None

    key = pack.names.get(match["item"])
    if not key:
        return None
    labels = {label for language in _packs().values() for label, item in language.names.items() if item == key}
    return Request(Target.STATUS, frozenset({key, *labels}))


def missing(code: str) -> str:
    """Explain how to make the menu bar available."""
    return _packs().get(code, _packs()["en"]).missing


def locate(reader: Reader, control: Request) -> Snapshot | None:
    """Make a draw-only snapshot with one unambiguous status item."""
    try:
        frames = {tuple(frame) for frame, labels in status_items(reader)
                  if any(_normalize(label) in control.labels for label in labels)}
    except (AttributeError, IndexError, OSError, OverflowError, RuntimeError, TypeError, ValueError):
        return None

    if len(frames) != 1:
        return None
    item = Element(1, "AXMenuBarItem", "status", "", enabled=False, frame=list(frames.pop()))
    return Snapshot(app={}, elements=[item])
