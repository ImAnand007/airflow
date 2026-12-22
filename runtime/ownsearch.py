from __future__ import annotations

from . import lang as L
from .pack import _Pack
from .playback import PlaybackContext, SiteCatalogue
from .searchgrammar import is_instruction_search
from .searchsites import filler_bounds, named_site_search, site_tokens


def is_own_search(pack: _Pack, catalogue: SiteCatalogue, query: str) -> bool:
    """Whether a search asks for something kept in the person's own mail, notes, chats or files.

    No results page knows what is there. A site that can be searched wins when the request names
    one, and a lesson ("how to sort my mail") is still a web search.

    Args:
        pack: The language of the request.
        catalogue: The known sites.
        query: What the request says after its search verb.
    """
    tokens, quoted_indices = site_tokens(query)
    folded = [L.fold(token) for token in tokens]
    first, last = filler_bounds(pack, folded)
    words = folded[first:last]
    if is_instruction_search(pack, words, 0, len(words)):
        return False

    context = PlaybackContext(pack, catalogue)
    opening = _opening_place_width(pack, words)
    if opening and quoted_indices.isdisjoint(range(first, first + opening)):
        return named_site_search(context, _topic_after(pack, words, opening)) is None
    if quoted_indices:
        return False

    return _asks_for_a_kept_thing(pack, words) and named_site_search(context, query) is None


def _opening_place_width(pack: _Pack, words: list[str]) -> int:
    """The words of the place a search opens with ("in my mail the invoice"), zero when none."""
    places = pack.own_places
    has_particle = bool(words) and words[0] in pack.search_particles - places.topic_starts
    start = _after_frame(pack, words, int(has_particle))
    is_owned = places.owners.intersection(words[:start])
    width = places.owned_width(words, start) if is_owned else places.named_width(words, start)
    if not width:
        return 0

    end = start + width
    while end < len(words) and words[end] in pack.folder_words | pack.app_words:
        end += 1

    follower = words[end] if end < len(words) else ""
    if has_particle:
        return end if is_owned or not follower or follower in places.topic_starts else 0

    return end if is_owned and follower in places.topic_starts & pack.search_particles else 0


def _after_frame(pack: _Pack, words: list[str], start: int) -> int:
    """The position after the articles and generic nouns before a name ("the folder", "my")."""
    frame = pack.articles | pack.folder_words | pack.app_words
    while start < len(words) and words[start] in frame:
        start += 1

    return start


def _topic_after(pack: _Pack, words: list[str], end: int) -> str:
    """What is searched for in the place, without the word that joins them ("for")."""
    is_joined = end < len(words) and words[end] in pack.search_particles

    return " ".join(words[end + int(is_joined):])


def _asks_for_a_kept_thing(pack: _Pack, words: list[str]) -> bool:
    """Whether the words name a document in an owned place ("the invoice in my mail").

    A place alone does not tell: "a filter to use in my photos" is about the photos.
    """
    places = pack.own_places
    for owner in range(2, len(words) - 1):
        if words[owner] not in places.owners or words[owner - 1] not in pack.place_particles:
            continue
        if places.owned_width(words, owner + 1) == len(words) - owner - 1:
            return _is_kept_thing(pack, words[:owner - 1])

    return False


def _is_kept_thing(pack: _Pack, topic: list[str]) -> bool:
    places = pack.own_places
    if topic[0] in pack.indefinite_articles or places.purposes.intersection(topic):
        return False

    name_end = next((index for index, word in enumerate(topic) if word in places.thing_links), len(topic))

    return name_end > 0 and topic[name_end - 1] in places.kept_things
