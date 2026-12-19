from __future__ import annotations

import re
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from . import lang as L

TOKEN = re.compile(r"\w+(?:['’]\w+)*")


class PlaybackPack(Protocol):
    fillers: list[tuple[str, ...]]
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
    task_markers: list[tuple[str, ...]]
    verbs: list[tuple[tuple[str, ...], str]]


class SiteCatalogue(Protocol):
    def sites(self) -> dict[str, str]:
        """The known sites by the names people say."""
        ...

    def is_search_root(self, url: str) -> bool:
        """Whether this root site has its own search results page."""
        ...

    def is_private(self, url: str) -> bool:
        """Whether this site belongs to the person and must stay local."""
        ...

    def search_url(self, url: str | None, query: str) -> str | None:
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


def query(pack: PlaybackPack, words: list[str], keep_articles: bool = False) -> tuple[str, bool]:
    """Remove a request for video once, preserving articles in the subject itself."""
    words = [word.strip('"“”«»') for word in words]
    words = [word for word in words if word]
    while words:
        folded = [bare(word) for word in words]
        prefix = starts(folded, 0, pack.fillers)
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
    words = [word.strip('"“”«»') for word in words]
    words = [word for word in words if word]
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


def _site_at_start(context: PlaybackContext, folded: list[str], start: int) -> tuple[int, str, int, int] | None:
    """The longest known searchable or private site with a joining particle at this start."""
    pack = context.pack
    sites = context.catalogue.sites()
    for length in range(min(4, len(folded) - start), 0, -1):
        name = " ".join(folded[start:start + length])
        url = sites.get(name)
        if url is None or not (context.catalogue.is_search_root(url) or context.catalogue.is_private(url)):
            continue
        end = start + length
        while end < len(folded) and folded[end] in pack.search_sections:
            end += 1
        before = ends(folded[:start], pack.site_before_joins)
        after = starts(folded, end, pack.site_joins)
        if not (before or (start == 0 and after)):
            continue
        if context.catalogue.is_private(url) or start - before == 0 or (end == len(folded) and before):
            return end, url, before, after

    return None


def split_named_site(context: PlaybackContext, tokens: list[str]) -> tuple[str | None, list[str]]:
    """The site named in these words with its joining particle, and the words left."""
    if not tokens:
        return None, tokens
    folded = [L.fold(token) for token in tokens]
    hit = None
    start = 0
    for index in range(len(folded) - 1, -1, -1):
        candidate = _site_at_start(context, folded, index)
        if candidate is not None and (hit is None or context.catalogue.is_private(candidate[1])):
            hit, start = candidate, index
        if hit is not None and context.catalogue.is_private(hit[1]):
            break
    if hit is None:
        return None, tokens
    end, url, before, after = hit
    left = start - before if before else 0
    right = end + after if left == 0 else end

    return url, tokens[:left] + tokens[right:]


def named_site_search(context: PlaybackContext, after: str) -> str | None:
    """The results URL when the clause names a site we know how to search, else None."""
    url, words = split_named_site(context, TOKEN.findall(after))
    if url is None:
        return None
    cleaned, _ = query(context.pack, words, keep_articles=is_play_site(url, context.catalogue))

    return context.catalogue.search_url(url, cleaned) if cleaned else None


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
