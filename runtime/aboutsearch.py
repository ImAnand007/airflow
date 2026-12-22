from __future__ import annotations

from . import playback


def site_topic_search(
    pack: playback.PlaybackPack, tokens: list[str], catalogue: playback.SiteCatalogue
) -> str | None:
    """The search address of a known site when a clause names a topic with an about phrase.

    "open the <site> article about X" and "open the article about X on <site>" both give that
    site's own search for X, the way "search X on <site>" already does.
    """
    context = playback.PlaybackContext(pack, catalogue)
    folded = [playback.bare(token) for token in tokens]
    start = _after_about(pack, folded)
    if start is None or start >= len(folded):
        return None
    url, topic = _site_and_topic(context, folded, tokens[start:])
    if url is None:
        return None
    cleaned, _ = playback.query(pack, topic)

    return catalogue.search_url(url, cleaned, pack.code) if cleaned else None


def _after_about(pack: playback.PlaybackPack, folded: list[str]) -> int | None:
    """The position just after the first about phrase, or None when there is none."""
    for start in range(len(folded)):
        width = playback.starts(folded, start, pack.about_words)
        if width:
            return start + width

    return None


def _site_and_topic(
    context: playback.PlaybackContext, folded: list[str], topic: list[str]
) -> tuple[str | None, list[str]]:
    """The site the clause names and the words left as its topic."""
    url, words = playback.split_named_site(context, topic)
    if url is not None:
        return url, words
    return _site_in(context, folded), topic


def _site_in(context: playback.PlaybackContext, folded: list[str]) -> str | None:
    """The address of the longest searchable known site named in these words, or None."""
    best: tuple[int, str] | None = None
    for name, url in context.catalogue.sites().items():
        if not context.catalogue.search_url(url, "q", context.pack.code):
            continue
        parts = name.split()
        count = len(parts)
        for start in range(len(folded) - count + 1):
            if folded[start:start + count] != parts:
                continue
            if best is None or count > best[0]:
                best = (count, url)

    return best[1] if best else None
