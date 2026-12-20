from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import lang
from .grounding import Query, unique, words
from .host.menubar import Reader, status_items
from .routing import Request, Target
from .snapshot import Element, Snapshot


@dataclass(frozen=True)
class Vocabulary:
    system: frozenset[str]
    names: dict[str, str]
    missing: str


@lru_cache(maxsize=1)
def _packs() -> dict[str, Vocabulary]:
    with (Path(lang.ROOT) / "data" / "menumarks.yaml").open(encoding="utf-8") as stream:
        source = yaml.safe_load(stream)

    packs = {}
    for code, data in source.items():
        names = {words(name): key for key, names in data["items"].items() for name in names}
        packs[code] = Vocabulary(frozenset(map(words, data["system"])), names, data["missing"])
    return packs


def request(tokens: list[str], code: str) -> Request | None:
    """Resolve system aliases only for a pointing request."""
    pack = _packs().get(code)
    if not pack or not tokens:
        return None

    text = f" {' '.join(tokens)} "
    system = pack.system.intersection(tokens)
    keys = {key for name, key in pack.names.items() if f" {name} " in text
            and (system or text.endswith(f" {name} "))}
    if len(keys) != 1:
        return None

    key = keys.pop()
    labels = {label for language in _packs().values() for label, item in language.names.items() if item == key}
    return Request(Target.STATUS, frozenset({key, *labels}))


def missing(code: str) -> str:
    """Explain how to make the menu bar available."""
    return _packs().get(code, _packs()["en"]).missing


def _indicators(reader: Reader) -> list[tuple[Element, tuple[str, ...]]]:
    try:
        entries = list(status_items(reader))
    except (AttributeError, IndexError, OSError, OverflowError, RuntimeError, TypeError, ValueError):
        return []

    return [(Element(index, "AXMenuBarItem", "status", labels[0], enabled=False, frame=frame), labels)
            for index, (frame, labels) in enumerate(entries, 1) if labels]


def _mark(item: Element) -> Snapshot:
    return Snapshot(app={}, elements=[Element(1, "AXMenuBarItem", "status", "", enabled=False, frame=item.frame)])


def locate(reader: Reader, control: Request) -> Snapshot | None:
    """Make a draw-only snapshot with one unambiguous status item."""
    matches = [item for item, labels in _indicators(reader) if any(words(label) in control.labels for label in labels)]
    return _mark(matches[0]) if len(matches) == 1 else None


def _mentioned(text: str, label: str) -> bool:
    name = words(label)
    return len(name) >= 3 and f" {name} " in text


def discover(reader: Reader, query: Query, window: Snapshot) -> Snapshot | None:
    """Compare unfamiliar system indicators with visible window labels for a mark only."""
    entries = _indicators(reader)
    if not entries:
        return None

    controls = [element for element in window.elements if not element.secure and not element.offscreen
                and element.label.strip() and not element.leaves and not element.seen]
    text = f" {words(query.text)} "
    indicators = [item for item, _ in entries]
    direct = [item for item, labels in entries if any(_mentioned(text, label) for label in labels)]
    direct.extend(item for item in controls if _mentioned(text, item.label))
    choice = unique(direct) if direct else query.compare(indicators + controls)
    if not any(choice.element is item for item in indicators):
        return None

    return _mark(choice.element)
