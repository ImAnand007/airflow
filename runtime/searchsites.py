from __future__ import annotations

import urllib.parse
from typing import TYPE_CHECKING

from . import lang as L
from . import quoted

if TYPE_CHECKING:
    from .playback import PlaybackContext, PlaybackPack


def site_tokens(text: str) -> tuple[list[str], set[int]]:
    """The words of a request and the positions of those inside quotation marks."""
    from .playback import TOKEN

    ranges = quoted.find_spans(text)
    matches = list(TOKEN.finditer(text))
    words = [match.group(0) for match in matches]
    inside = {index for index, match in enumerate(matches)
              if quoted.is_inside(ranges, match.start(), match.end())}

    return words, inside


def _before_join(pack: PlaybackPack, folded: list[str], start: int) -> int:
    """The width of a joining phrase and any search articles between it and a site at start."""
    from .playback import ends

    before = ends(folded[:start], pack.site_before_joins)
    if before:
        return before
    for position in range(start - 1, -1, -1):
        if folded[position] not in pack.search_articles:
            break
        join = ends(folded[:position], pack.site_before_joins)
        if join:
            return start - position + join

    return 0


def filler_bounds(pack: PlaybackPack, folded: list[str]) -> tuple[int, int]:
    """Start and end positions left after the filler phrases at either end."""
    from .playback import ends, starts

    start = 0
    while start < len(folded):
        width = starts(folded[start:], 0, pack.fillers)
        if not width:
            break
        start += width

    end = len(folded)
    while end > start:
        width = ends(folded[:end], pack.fillers)
        if not width:
            break
        end -= width

    return start, end


def _subject_start(pack: PlaybackPack, folded: list[str]) -> int:
    """The position after the leading fillers that cannot belong to the subject."""
    from .playback import filler_before_subject

    start = 0
    while width := filler_before_subject(pack, folded[start:]):
        start += width

    return start


def _is_video_frame(pack: PlaybackPack, words: list[str]) -> bool:
    """Whether these words are a video-request frame that joins a site."""
    return any(tuple(words) == phrase for phrase in pack.video_prefixes)


def _site_at_start(
    context: PlaybackContext,
    folded: list[str],
    start: int,
    quoted_indices: set[int],
) -> tuple[int, str, int, int] | None:
    """The longest known searchable site with a joining particle at this start."""
    from .playback import starts

    pack = context.pack
    sites = context.catalogue.sites()
    for length in range(min(4, len(folded) - start), 0, -1):
        name = " ".join(folded[start:start + length])
        url = sites.get(name)
        if url is None or not context.catalogue.is_search_root(url):
            continue
        if not quoted_indices.isdisjoint(range(start, start + length)):
            continue
        end = start + length
        while end < len(folded) and folded[end] in pack.search_sections:
            end += 1
        before = _before_join(pack, folded, start)
        after = starts(folded, end, pack.site_joins)
        if not (before or (start == 0 and after)):
            continue
        in_video_frame = bool(before) and _is_video_frame(pack, folded[:start])
        is_at_edge = start - before == 0 or (end == len(folded) and before)
        if is_at_edge or in_video_frame:
            return end, url, before, after

    return None


def split_named_site(
    context: PlaybackContext,
    tokens: list[str],
    quoted_indices: set[int] | None = None,
) -> tuple[str | None, list[str]]:
    """The site named in these words with its joining particle, and the words left."""
    if not tokens:
        return None, tokens
    quoted_indices = quoted_indices or set()
    folded = [L.fold(token) for token in tokens]
    first, last = filler_bounds(context.pack, folded)
    opening = tokens[_subject_start(context.pack, folded):first]
    quoted_indices = {index - first for index in quoted_indices if first <= index < last}
    tokens = tokens[first:last]
    folded = folded[first:last]

    if not folded:
        return None, opening

    hit = None
    start = 0
    for index in range(len(folded) - 1, -1, -1):
        candidate = _site_at_start(context, folded, index, quoted_indices)
        if candidate is not None:
            hit, start = candidate, index
            break
    if hit is None:
        return None, opening + tokens
    end, url, before, after = hit
    left = start - before if before else 0
    right = end + after if left == 0 else end

    subject = opening + tokens[:left] if left else []

    return url, subject + tokens[right:]


def named_site_search(context: PlaybackContext, after: str) -> str | None:
    """The results URL when the clause names a site we know how to search, else None."""
    from .playback import is_play_site, query

    tokens, quoted_indices = site_tokens(after)
    url, words = split_named_site(context, tokens, quoted_indices)
    if url is None:
        return None
    cleaned, _ = query(context.pack, words, is_play_site(url, context.catalogue), literal=bool(quoted_indices))

    return context.catalogue.search_url(url, cleaned, context.pack.code) if cleaned else None


def named_site(context: PlaybackContext, after: str) -> str | None:
    """The address of the site the clause names, else None."""
    return split_named_site(context, *site_tokens(after))[0]


def is_unasked_web_search(search: str, web_search: str, asked_site: str | None) -> bool:
    """Whether a search goes to the whole web although the request asked for no web search engine."""
    engine = urllib.parse.urlparse(web_search).netloc

    return urllib.parse.urlparse(search).netloc == engine and urllib.parse.urlparse(asked_site or "").netloc != engine
