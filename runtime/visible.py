from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import lang, menumarks
from .routing import Request, Target
from .snapshot import Element, Snapshot

PLAY_ICONS = frozenset({"▶", "▶️", "▷", "⏵"})
NAVIGATION_REGIONS = frozenset({"navigation", "sidebar", "complementary"})
ENTRY_KINDS = frozenset({"row", "cell", "link", "button", "tab"})
SHORTCUT = re.compile(r"\s*\(\w\)$")


@dataclass(frozen=True)
class Rules:
    media: re.Pattern[str]
    topic: re.Pattern[str]
    labels: frozenset[str]
    errors: dict[Target, str]


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", lang.fold(text)))


def _parse(data: dict[str, object]) -> Rules:
    labels = data.get("labels", [])
    if not isinstance(labels, list) or not all(isinstance(item, str) and item for item in labels):
        raise ValueError("invalid visible playback labels")
    errors = {Target.MEDIA: data.get("missing_media"), Target.TOPIC: data.get("missing_topic")}
    return Rules(re.compile(data["media"]), re.compile(data.get("topic", "(?!)")),
                 frozenset(_words(label) for label in labels),
                 {target: text for target, text in errors.items() if isinstance(text, str)})


@lru_cache(maxsize=1)
def _rules() -> dict[str, Rules]:
    with (Path(lang.ROOT) / "data" / "visible.yaml").open(encoding="utf-8") as stream:
        return {code: _parse(data) for code, data in yaml.safe_load(stream).items()}


@lru_cache(maxsize=1)
def _labels() -> frozenset[str]:
    return frozenset.union(*(pack.labels for pack in _rules().values()))


def request(text: str, code: str) -> Request | None:
    """Distinguish references to visible items from searches for new content."""
    words = _words(text)
    for language in dict.fromkeys((code, *lang.fallbacks())):
        if indicator := menumarks.request(words, language):
            return indicator
        rules = _rules().get(language)
        if rules is None:
            continue
        if rules.media.fullmatch(words):
            return Request(Target.MEDIA, _labels())
        match = rules.topic.fullmatch(words)
        if match:
            return Request(Target.TOPIC, frozenset(match["topic"].split()))
    return None


def missing(target: Target, code: str) -> str:
    """Explain why no local action was dispatched."""
    default = _rules()["en"].errors[target]
    return _rules().get(code, _rules()["en"]).errors.get(target, default)


def _play(element: Element, labels: frozenset[str]) -> bool:
    if element.kind != "button" or element.href or element.subrole == "AXCloseButton":
        return False
    label = element.label.strip()
    return label in PLAY_ICONS or _words(SHORTCUT.sub("", label)) in labels


def _entry(element: Element, topic: frozenset[str]) -> bool:
    if element.kind not in ENTRY_KINDS or not topic:
        return False
    if element.region not in NAVIGATION_REGIONS:
        if element.kind not in {"row", "cell", "tab"} or element.in_web:
            return False
    return topic.issubset(_words(element.label).split())


def find(snapshot: Snapshot, control: Request) -> Element | None:
    """Return a unique matching native or web control from a fresh accessibility tree."""
    if snapshot.context_menu or snapshot.dialog or snapshot.scope:
        return None
    matches = []
    for item in snapshot.elements:
        if not item.enabled or item.offscreen or item.seen or item.secure or item.leaves or item.handle is None:
            continue
        if control.target is Target.MEDIA and _play(item, control.labels):
            matches.append(item)
        if control.target is Target.TOPIC and _entry(item, control.labels):
            matches.append(item)
    return matches[0] if len(matches) == 1 else None
