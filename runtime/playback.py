from __future__ import annotations

import re
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from . import identifiers, lang as L
from .phrases import PhraseIndex
from .searchsites import (is_unasked_web_search as is_unasked_web_search, named_site as named_site,
                          named_site_search as named_site_search, site_tokens as site_tokens,
                          split_named_site as split_named_site)

TOKEN = re.compile(rf"{L.WORD_PATTERN}(?:['’]{L.WORD_PATTERN})*")


class PlaybackPack(Protocol):
    code: str
    fillers: list[tuple[str, ...]]
    subject_openings: Sequence[tuple[str, ...]]
    topic_modifiers: set[str]
    search_references: set[str]
    about_words: Sequence[tuple[str, ...]]
    contractions: dict[str, tuple[str, ...]]
    video_prefixes: list[tuple[str, ...]]
    search_prefixes: list[tuple[str, ...]]
    search_articles: set[str]
    indefinite_articles: set[str]
    articles: set[str]
    media_suffixes: list[tuple[str, ...]]
    web_place: list[tuple[str, ...]]
    search_sections: set[str]
    site_before_joins: list[tuple[str, ...]]
    site_joins: list[tuple[str, ...]]
    media_words: set[str]
    media_verbs: list[tuple[str, ...]]
    task_markers: Sequence[tuple[str, ...]]
    verbs: list[tuple[tuple[str, ...], str]]


class SiteCatalogue(Protocol):
    def sites(self) -> dict[str, str]:
        """The known sites by the names people say."""
        ...

    def is_search_root(self, url: str) -> bool:
        """Whether this root site has its own search results page."""
        ...

    def search_url(self, url: str | None, query: str, language: str) -> str | None:
        """The search-results URL of the site that `url` belongs to."""
        ...

    def play_site(self) -> str | None:
        """The configured site where playback searches happen."""
        ...


@dataclass(frozen=True)
class PlaybackContext:
    pack: PlaybackPack
    catalogue: SiteCatalogue


def bare(word: str) -> str:
    """The folded word without the punctuation around it."""
    return L.fold(word).strip(" .,;!?¿¡\"“”«»")


def starts(tokens: list[str], start: int, phrases: Sequence[tuple[str, ...]]) -> int:
    """Length of the longest phrase found at tokens[start:], 0 when none."""
    if isinstance(phrases, PhraseIndex):
        return phrases.width_at(tokens, start)
    if start < 0:
        return _negative_start_width(tokens, start, phrases)
    if start >= len(tokens):
        return 0

    first = tokens[start]
    token_count = len(tokens)
    for phrase in phrases:
        if not phrase:
            return 0
        if phrase[0] != first:
            continue
        width = len(phrase)
        if width == 1:
            return 1
        if start + width <= token_count and tuple(tokens[start:start + width]) == phrase:
            return width

    return 0


def _negative_start_width(tokens: list[str], start: int, phrases: Sequence[tuple[str, ...]]) -> int:
    for phrase in phrases:
        if tuple(tokens[start:start + len(phrase)]) == phrase:
            return len(phrase)

    return 0


def ends(tokens: list[str], phrases: Sequence[tuple[str, ...]]) -> int:
    """Length of the longest phrase found at the end of tokens, 0 when none."""
    for phrase in phrases:
        if len(phrase) <= len(tokens) and tuple(tokens[len(tokens) - len(phrase):]) == phrase:
            return len(phrase)

    return 0


def filler_before_subject(pack: PlaybackPack, tokens: list[str]) -> int:
    """Length of the filler these words start with, 0 when it can belong to what is searched for or played."""
    filler = starts(tokens, 0, pack.fillers)
    if filler > starts(tokens, 0, pack.subject_openings):
        return filler

    following = tokens[filler:]
    subject_starters = pack.search_articles | pack.topic_modifiers | pack.search_references
    if subject_starters.intersection(following[:1]) or (filler and filler_before_subject(pack, following)):
        return filler

    return 0


def remove_prefix(
    pack: PlaybackPack,
    words: list[str],
    prefixes: Sequence[tuple[str, ...]],
) -> tuple[list[str], tuple[str, ...] | None]:
    """Words after the longest matching prefix, or the same words and None."""
    if not words or not prefixes:
        return words, None
    direct = [L.fold(word).strip(".,;!?") for word in words]
    for prefix in prefixes:
        if tuple(direct[:len(prefix)]) == prefix:
            return words[len(prefix):], prefix
    expanded: list[tuple[str, str, int]] = []
    for index, word in enumerate(words):
        folded = L.fold(word).strip(".,;!?")
        pieces = pack.contractions.get(folded)
        if pieces:
            expanded.extend((piece, piece, index) for piece in pieces)
        else:
            expanded.append((folded, word, index))
    folded = [item[0] for item in expanded]
    for prefix in prefixes:
        if tuple(folded[:len(prefix)]) != prefix:
            continue
        consumed = len(prefix)
        last_origin = expanded[consumed - 1][2]
        if consumed < len(expanded) and expanded[consumed][2] == last_origin:
            lead = [item[1] for item in expanded[consumed:] if item[2] == last_origin]
            return lead + words[last_origin + 1:], prefix
        next_origin = expanded[consumed][2] if consumed < len(expanded) else len(words)
        return words[next_origin:], prefix

    return words, None


def query(pack: PlaybackPack, words: list[str], keep_articles: bool = False, *, literal: bool = False) -> tuple[str, bool]:
    """Remove a request for video once, preserving articles in the subject itself."""
    words = [word.strip('"“”«»') for word in words]
    words = [word for word in words if word]
    while words:
        folded = [bare(word) for word in words]
        prefix = filler_before_subject(pack, folded)
        if prefix:
            words = words[prefix:]
            continue
        suffix = ends(folded, pack.fillers)
        if suffix:
            words = words[:-suffix]
            continue
        break
    words, video_prefix = remove_prefix(pack, words, pack.video_prefixes)
    is_video = video_prefix is not None
    if not is_video:
        dropped = pack.indefinite_articles if keep_articles else pack.search_articles
        while len(words) > 1 and words[0].islower() and L.fold(words[0]).strip(".,;!?") in dropped:
            words = words[1:]
    while True:
        words, prefix = remove_prefix(pack, words, pack.search_prefixes)
        if prefix is None:
            break

    if not literal:
        words = identifiers.normalize(words, pack.code, pack.indefinite_articles)
    return " ".join(words).strip(" .,;!?¿¡"), is_video


def play_query(pack: PlaybackPack, words: list[str]) -> str:
    """The title or subject of a playback request, without its media frame or kind."""
    cleaned, _ = query(pack, words)
    parts = cleaned.split()
    while len(parts) > 1 and bare(parts[0]) in pack.articles:
        parts = parts[1:]
    suffixes = [phrase for phrase in pack.media_suffixes if len(phrase) == 1]
    if len(parts) > 1 and ends([bare(parts[-1])], suffixes):
        parts = parts[:-1]
        while len(parts) > 1 and bare(parts[0]) in pack.articles:
            parts = parts[1:]

    return " ".join(parts).strip(" .,;!?¿¡")


def without_web(pack: PlaybackPack, words: list[str]) -> list[str]:
    """The words to search for, without "the web" named as the place at either end."""
    folded = [L.fold(word).strip(".,;!?") for word in words]
    for place in pack.web_place:
        width = len(place)
        if len(words) > width and tuple(folded[:width]) == place:
            return words[width:]
        if len(words) > width and tuple(folded[-width:]) == place:
            return words[:-width]

    return words


def is_play_site(url: str | None, catalogue: SiteCatalogue) -> bool:
    """Whether this address is the configured site where playback searches happen."""
    play_site = catalogue.play_site()
    if not url or not play_site:
        return False
    address = urllib.parse.urlparse(url).netloc.lower()
    expected = urllib.parse.urlparse(str(play_site)).netloc.lower()

    return address == expected


def mentions_play_site(context: PlaybackContext, tokens: list[str]) -> bool:
    """Whether these words name the configured playback site."""
    folded = [bare(token) for token in tokens]
    for name, url in context.catalogue.sites().items():
        if not is_play_site(url, context.catalogue):
            continue
        parts = name.split()
        if any(tuple(folded[start:start + len(parts)]) == tuple(parts)
               for start in range(len(folded) - len(parts) + 1)):
            return True

    return False


def matches_media_verb(pack: PlaybackPack, tokens: list[str]) -> bool:
    """Whether the clause's verb is one that only means playback with a media target."""
    return any(len(phrase) <= len(tokens) and tuple(tokens[-len(phrase):]) == phrase
               for phrase in pack.media_verbs)


def media_request(context: PlaybackContext, tokens: list[str], allow_site: bool = False) -> bool:
    """Whether the words ask for playback or a video, not a person or an unrelated action."""
    folded = [bare(token) for token in tokens]
    words = [word for word in folded if word not in context.pack.articles]
    if not words:
        return False
    if words[0] in context.pack.media_words:
        return True
    if starts(folded, 0, context.pack.video_prefixes):
        return True
    mentioned = mentions_play_site(context, tokens)
    if allow_site and mentioned:
        return True

    return any(word in context.pack.media_words for word in words) and mentioned


def strip_question_frame(pack: PlaybackPack, text: str) -> str:
    """Drop a leading "I want to know" style request frame from a question."""
    found = list(TOKEN.finditer(text))
    tokens = [L.fold(match.group(0)) for match in found]
    offset = 0
    while offset < len(tokens) and (width := starts(tokens, offset, pack.fillers)):
        offset += width
    markers = set(pack.task_markers)
    for phrase, intent in pack.verbs:
        if intent != "ask" or tuple(tokens[offset:offset + len(phrase)]) != phrase:
            continue
        if phrase not in markers:
            after = offset + len(phrase)
            start = found[after].start() if after < len(tokens) else len(text)
            return text[start:].strip(" ,.;:¿¡")
        break
    if offset:
        return text[found[offset].start():].strip(" ,.;:¿¡")

    return text.strip(" ,.;:¿¡")
