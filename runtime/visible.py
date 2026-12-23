from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import lang, menumarks
from .grounding import Choice, Query, unique, words
from .pack import _Pack, _content, _phrases, _strip_phrases
from .phrases import PhraseIndex
from .playback import ends
from .routing import Request, Target
from .site_catalog import config
from .snapshot import Element, Snapshot

PLAY_ICONS = frozenset({"▶", "▶️", "▷", "⏵"})
NAVIGATION_REGIONS = frozenset({"navigation", "sidebar", "complementary"})
ENTRY_KINDS = frozenset({"row", "cell", "link", "button", "tab"})
SHORTCUT = re.compile(r"\s*\(\w\)$")
MINIMUM_TOPIC_LENGTH = 4
LONGEST_BARE_SUBJECT = 2        # "it", "this video": more words describe one of several


@dataclass(frozen=True)
class Rules:
    media: re.Pattern[str] | None
    playback: PhraseIndex
    playback_of_it: PhraseIndex
    objects: frozenset[str]
    shown: frozenset[str]
    from_start: PhraseIndex
    again: PhraseIndex
    connectors: frozenset[str]
    labels: frozenset[str]
    navigate: tuple[tuple[str, ...], ...]
    collections: frozenset[str]
    references: frozenset[str]
    errors: dict[Target, str]


def _terms(data: dict, key: str) -> frozenset[str]:
    labels = data.get(key, [])
    if not isinstance(labels, list) or not all(isinstance(item, str) and item for item in labels):
        raise ValueError(f"invalid visible {key}")

    return frozenset(words(label) for label in labels)


def _parse(data: dict) -> Rules:
    errors = {Target.MEDIA: data.get("missing_media"), Target.TOPIC: data.get("missing_topic")}
    navigation = tuple(tuple(term.split()) for term in _terms(data, "navigate"))

    return Rules(re.compile(data["media"]) if data.get("media") else None,
                 _phrases(_terms(data, "playback")), _phrases(_terms(data, "playback_of_it")),
                 _terms(data, "objects"), _terms(data, "shown"), _phrases(_terms(data, "from_start")),
                 _phrases(_terms(data, "again")),
                 _terms(data, "connectors"),
                 _terms(data, "labels"), navigation,
                 _terms(data, "collections"), _terms(data, "references"),
                 {target: text for target, text in errors.items() if isinstance(text, str)})


@lru_cache(maxsize=1)
def _rules() -> dict[str, Rules]:
    with (Path(lang.ROOT) / "data" / "visible.yaml").open(encoding="utf-8") as stream:
        return {code: _parse(data) for code, data in yaml.safe_load(stream).items()}


@lru_cache(maxsize=4)
def media(is_from_start: bool = False, *, is_described: bool = False) -> Request:
    """Limit playback to the current window."""
    labels = frozenset.union(*(pack.labels for pack in _rules().values()))

    return Request(Target.MEDIA, labels, is_from_start, is_described)


def relative(pack: _Pack, subject: list[str]) -> bool:
    """Keep relative references out of automatic playback searches."""
    rules = _rules().get(pack.code)
    if not rules or not subject or subject[0] in pack.indefinite_articles or pack.game_words.intersection(subject):
        return False

    return bool((pack.references | rules.references).intersection(subject))


def _names_a_site(tokens: list[str], pack: _Pack) -> bool:
    """Whether these words are the whole name of a known site, one that may start like "chat gpt"."""
    name = [token for token in _strip_phrases(tokens, pack.target_noise) if token not in pack.app_words]
    while name and name[0] in pack.articles:
        name = name[1:]
    name = name[:len(name) - ends(name, pack.fillers)]

    return " ".join(name) in config()["sites"]


def _navigation(tokens: list[str], rules: Rules, pack: _Pack) -> Request | None:
    start = pack.fillers.width_at(tokens, 0)
    for phrase in rules.navigate:
        end = start + len(phrase)
        if tuple(tokens[start:end]) != phrase or tokens[end:end + 1] and tokens[end] in pack.indefinite_articles:
            continue                         # "a new tab" is none of those that are there

        subject = _content(tokens[end:], pack.fillers, pack.articles)
        if len(subject) > 1 and subject[0] in rules.collections and not _names_a_site(tokens[end:], pack):
            boundary = max((i for i in range(end, len(tokens)) if tokens[i] in rules.connectors), default=end)
            topic = _content(tokens[boundary + 1:], pack.fillers, pack.articles)
            return Request(Target.TOPIC, frozenset(topic or subject[1:]))

    return None


def _shown_playback(tokens: list[str], rules: Rules, pack: _Pack) -> Request | None:
    """Playback of what is in front, when the words give it no title: "the presentation", "it from the start"."""
    said = tokens[pack.fillers.width_at(tokens, 0):len(tokens) - ends(tokens, pack.fillers)]
    from_start, again = ends(said, rules.from_start), ends(said, rules.again)
    subject = said[:len(said) - (from_start or again)]
    width = rules.playback_of_it.width_at(subject, 0)
    if width:
        return media(from_start > 0) if len(subject) == width else None

    width = rules.playback.width_at(subject, 0)
    article, thing = subject[width:-1], " ".join(subject[width:][-1:])
    if not width or len(article) > 1 or pack.indefinite_articles.intersection(article):
        return None
    if thing in rules.objects | rules.shown and pack.definite_articles.issuperset(article):
        is_told = bool(from_start or again or (article and thing in rules.shown))
        return media(bool(from_start or again)) if is_told else None

    is_it = not thing or thing in pack.references | rules.references

    return media(True) if from_start and is_it else None


def request(tokens: list[str], code: str, pack: _Pack) -> Request | None:
    """Determine the scope of an action without selecting a destination."""
    text = words(" ".join(tokens))
    for language in dict.fromkeys((code, *lang.fallbacks())):
        if any(phrases.occurs_in(tokens) for phrases in pack.point.values()):
            if indicator := menumarks.request(tokens, language):
                return indicator
        rules = _rules().get(language)
        if rules is None:
            continue
        if rules.media and rules.media.fullmatch(text):
            return media()
        content = _content(tokens, pack.fillers, pack.articles)
        width = rules.playback.width_at(content, 0)
        if width and len(content) == width + 1 and content[-1] in rules.objects:
            return media()
        if width and len(content) > width and content[-1] in rules.objects and relative(pack, list(content[width:])):
            return media(is_described=len(content) > width + LONGEST_BARE_SUBJECT)
        if playback := _shown_playback(tokens, rules, pack):
            return playback
        if navigation := _navigation(tokens, rules, pack):
            return navigation
    return None


def missing(target: Target, code: str) -> str:
    """Explain why no local action was dispatched."""
    default = _rules()["en"].errors[target]
    return _rules().get(code, _rules()["en"]).errors.get(target, default)


def _play(element: Element, labels: frozenset[str]) -> bool:
    if element.kind != "button" or element.href or element.subrole == "AXCloseButton":
        return False

    label = element.label.strip()
    return label in PLAY_ICONS or words(SHORTCUT.sub("", label)) in labels


def entry(element: Element) -> bool:
    """Identify a navigational control in the current window."""
    if element.kind not in ENTRY_KINDS or not element.label.strip():
        return False

    return element.region in NAVIGATION_REGIONS or (
        element.kind in {"row", "cell", "tab"} and not element.in_web
    )


def available(item: Element) -> bool:
    """Exclude hidden, disabled, insecure or external candidates."""
    return (item.enabled and not item.offscreen and not item.seen and not item.secure and not item.leaves
            and item.handle is not None and item.subrole != "AXCloseButton")


def find(snapshot: Snapshot, control: Request | None, query: Query) -> Choice:
    """Resolve a scoped request or compare an unresolved destination with visible entries."""
    if snapshot.context_menu or snapshot.dialog or snapshot.scope:
        return Choice()

    usable = [item for item in snapshot.elements if available(item)]
    if control and control.target is Target.MEDIA:
        return unique([item for item in usable if _play(item, control.labels)])

    entries = [item for item in usable if entry(item)]
    if control:
        topic = {term for term in control.labels if len(term) >= MINIMUM_TOPIC_LENGTH}
        matches = [item for item in entries if topic and topic.issubset(words(item.label).split())]
        if matches:
            return unique(matches)

    return query.destination(entries)


def same_entries(before: Snapshot, after: Snapshot) -> bool:
    """Require the same choices after local comparison, including possible new duplicates."""
    if after.dialog or after.scope or after.context_menu:
        return False

    def identity(snapshot: Snapshot) -> list[tuple[int, str, str, str]]:
        return [(item.id, item.kind, item.label, item.region) for item in snapshot.elements
                if available(item) and entry(item)]

    return identity(before) == identity(after)
