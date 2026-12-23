from __future__ import annotations

from collections.abc import Mapping, Sequence

from .pack import _Pack, _content, _strip_phrases
from .playback import starts as _starts

SearchRoot = tuple[tuple[str, ...], str, int]
SearchRoots = Mapping[str, Sequence[SearchRoot]]
_COMMAND_INTENTS = frozenset({"search", "open", "play", "scroll", "window", "player"})


def site_in_range(folded: list[str], start: int, end: int,
                  search_roots: SearchRoots) -> tuple[int, int, str] | None:
    """Return the longest searchable root site inside a token range."""
    best: tuple[int, int, str] | None = None
    best_rank = 0
    for index in range(start, end):
        for parts, url, rank in search_roots.get(folded[index], ()):
            size = len(parts)
            if index + size > end or tuple(folded[index:index + size]) != parts:
                continue
            if best is None or size > best[1] or (size == best[1] and rank < best_rank):
                best = (index, size, url)
                best_rank = rank

    return best


def site_prefix_length(pack: _Pack, folded: list[str], search_roots: SearchRoots) -> int:
    """Return the length of a joining word and searchable root site at the start, or zero."""
    offset = 1 if folded and folded[0] in pack.site_before_words else 0
    hit = site_in_range(folded, offset, len(folded), search_roots)
    if hit is None or hit[0] != offset:
        return 0

    return offset + hit[1]


def segment_intent(pack: _Pack, tokens: list[str], start: int, search_roots: SearchRoots) -> str:
    """Return the verb intent a segment starts with after fillers and a leading site."""
    position = start
    while position < len(tokens):
        width = _starts(tokens, position, pack.fillers)
        if not width:
            break
        position += width
    if position >= len(tokens):
        return "none"

    site = site_prefix_length(pack, tokens[position:], search_roots)
    offsets = (position + site, position) if site else (position,)
    for offset in offsets:
        intent, _ = verb(pack, tokens, offset)
        if intent != "none":
            return intent

    return "none"


def has_sort_evidence(pack: _Pack, tokens: list[str], offset: int, width: int) -> bool:
    """Whether these words positively ask to order results according to the pack."""
    clause_end = next(
        (index for index in range(offset + width, len(tokens)) if _starts(tokens, index, pack.conj)),
        len(tokens),
    )
    if sort_how(pack, tokens[offset:clause_end]):
        return True

    return _starts(tokens, offset, pack.task_markers) > width


def is_order(pack: _Pack, tokens: list[str], start: int) -> bool:
    """Whether the words at this position ask for something with what a search found ("book it", "buy two tickets")."""
    if pack.search_breaks.width_at(tokens, start):
        return True

    return pack.orders.begins(tokens, start) and not pack.orders.is_for_a_purpose(tokens[:start])


def splits_search(pack: _Pack, tokens: list[str], start: int, search_roots: SearchRoots) -> bool:
    """Whether a conjunction after a search starts a command instead of more query words."""
    position = start
    while position < len(tokens):
        width = _starts(tokens, position, pack.fillers)
        if not width:
            break
        position += width
    if position >= len(tokens):
        return False
    if is_order(pack, tokens, position):
        return True

    site = site_prefix_length(pack, tokens[position:], search_roots)
    offsets = (position + site, position) if site else (position,)
    for offset in offsets:
        intent, width = verb(pack, tokens, offset)
        if intent == "none":
            continue
        if intent in _COMMAND_INTENTS:
            return True
        if has_sort_evidence(pack, tokens, offset, width):
            return True

        remaining = [token for token in tokens[offset + width:offset + width + 3]
                     if token not in pack.articles]
        return bool(remaining) and remaining[0] in pack.ordinals

    return False


def is_instruction_search(pack: _Pack, tokens: list[str], start: int, end: int) -> bool:
    """Whether a search query carries a how-to question frame up to this position."""
    return any(_starts(tokens[:end], index, pack.search_instruction_patterns)
               for index in range(start, end))


def keeps_search_conjunction(
    pack: _Pack,
    tokens: list[str],
    start: int,
    position: int,
    width: int,
    search_roots: SearchRoots,
) -> bool:
    """Whether a conjunction belongs to a search query rather than starting a command."""
    is_query = (
        segment_intent(pack, tokens, start, search_roots) == "search"
        or is_video_clause(pack, tokens[start:position])
    )
    if not is_query:
        return False
    if is_instruction_search(pack, tokens, start, position):
        return True

    return not splits_search(pack, tokens, position + width, search_roots)


def search_noun_joins(pack: _Pack, tokens: list[str]) -> bool:
    """Whether these words only join a light verb to a site and its search noun."""
    allowed = pack.articles | pack.search_articles | pack.indefinite_articles | pack.search_particles
    allowed |= {word for phrase in pack.site_joins for word in phrase}

    return all(token in allowed for token in tokens)


def search_noun(
    pack: _Pack,
    tokens: list[str],
    raw_tokens: list[str],
    start: int,
    end: int,
    search_roots: SearchRoots,
) -> tuple[int, str] | None:
    """Return the consumed length and site mention for a light-verb site search."""
    verb_at = start
    while verb_at < end and (width := _starts(tokens[verb_at:end], 0, pack.search_noun_prefixes)):
        verb_at += width
    verb_length = _starts(tokens[verb_at:end], 0, pack.search_noun_verbs)
    if not verb_length:
        return None

    noun_at = next(
        (position for position in range(verb_at + verb_length, min(end, verb_at + 8))
         if tokens[position] in pack.search_nouns),
        None,
    )
    if noun_at is None:
        return None

    site = site_in_range(tokens, verb_at + verb_length, noun_at, search_roots)
    if site is None:
        return None

    site_start, site_size, _ = site
    between = tokens[verb_at + verb_length:site_start] + tokens[site_start + site_size:noun_at]
    if not search_noun_joins(pack, between):
        return None

    mention = " ".join(raw_tokens[site_start:site_start + site_size])
    site_text = f"{pack.search_join} {mention}".strip()

    return noun_at + 1 - start, site_text


def open_request(pack: _Pack, tokens: list[str], start: int) -> tuple[int, str] | None:
    """Return the length and open intent when a polite prefix wraps an open action."""
    position = start
    while (width := _starts(tokens, position, pack.open_prefixes)):
        position += width
    if position == start:
        return None

    width = _starts(tokens, position, pack.open_actions)
    if not width:
        return None

    return position + width - start, "open"


def wanted_open(pack: _Pack, tokens: list[str], start: int) -> tuple[int, str] | None:
    """Return the length and want intent when a want phrase asks for an open state."""
    width = _starts(tokens, start, pack.want_words)
    if not width:
        return None
    if not any(word in pack.open_states for word in tokens[start + width:]):
        return None

    return width, "want"


def sort_how(pack: _Pack, tokens: list[str]) -> str:
    """Return the price order a clause names, or an empty string."""
    words = list(_content(tokens, pack.fillers, pack.articles))
    core = tuple(_strip_phrases(words, pack.sort_frames))
    if not core:
        return ""

    for how, phrases in pack.sort_words.items():
        if core in phrases:
            return how

    return ""


def verb(pack: _Pack, tokens: list[str], start: int) -> tuple[str, int]:
    """Return the intent and length of the verb phrase at this position."""
    wanted = pack.want_words.width_at(tokens, start)
    if wanted and pack.video_prefixes.width_at(tokens, start + wanted):
        return "search", wanted
    direct = pack.verb_index.find(tokens, start)
    candidates = [
        candidate for candidate in (direct, open_request(pack, tokens, start), wanted_open(pack, tokens, start))
        if candidate is not None
    ]
    if not candidates:
        return "none", 0

    length, intent = max(candidates, key=lambda candidate: candidate[0])
    return intent, length


def is_video_clause(pack: _Pack, tokens: list[str]) -> bool:
    """Whether the clause carries a video frame, so a later conjunction stays in its subject."""
    return pack.video_prefixes.occurs_in(tokens)
