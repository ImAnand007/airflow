from __future__ import annotations

import difflib
import os
import re
import urllib.parse
from dataclasses import dataclass

import yaml

from . import aboutsearch, apps, environment, negation, ownsearch, playback, quoted, references, routing
from . import appswitch, awaited, clausewords, commandwords, dictation, jotted, lang as L, searchgrammar, visible
from .pack import (
    PackSource,
    _Pack,
    _content,
    _control_words,
    _player_line,
    _strip_phrases,
    application_after_filler,
    without_app_words,
)
from .pack import scroll_phrases as _cached_scroll_phrases
from .playback import TOKEN as _TOKEN, ends as _ends, starts as _starts
from .progress.goals import parse_goal
from .spokenaddress import address_of
from .site_catalog import _is_search_root as _is_search_root, config as config
from .site_urls import (
    _DOMAIN as _DOMAIN,
    _SITES as _SITES,
    _TLDS as _TLDS,
    _site_address as _site_address,
    player_key as player_key,
    site_fact as site_fact,
    site_handle_url as site_handle_url,
    site_people_url as site_people_url,
    site_search_url as site_search_url,
    site_sort_url as site_sort_url,
)
from .until import repeatable_line, without_until
from .verbindex import near as _near

READY, WAIT, BRAIN = "ready", "wait", "brain"
_ON_SCREEN_FIRST = frozenset((routing.Target.CLOSE, routing.Target.PLAY, routing.Target.MEDIA))
# A name said with a possessive ("Ada Lovelace's profile") carries the marker, not the name.
_POSSESSIVE = re.compile(r"['’]s$", re.I)
# A handle names an account on a site: letters, digits, dot, dash, underscore, nothing else.
_HANDLE = re.compile(r"^[A-Za-z0-9._-]+$")
_AT_HANDLE = re.compile(r"(?<!\w)@([A-Za-z0-9._-]+)")


def _read_scroll_phrases() -> dict:
    with open(os.path.join(L.ROOT, "data", "scroll.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def scroll_phrases() -> dict:
    """data/scroll.yaml (direction -> the phrases people say), read once."""
    return _cached_scroll_phrases(_read_scroll_phrases)


@dataclass
class Step:
    index: int
    intent: str            # open | search | scroll | other | none
    status: str            # ready | wait | brain
    line: str | None       # the action line when ready
    text: str              # the clause as heard
    ordinal: int = 0       # "the first one" = 1, "the last" = -1: the nth result of the page in front
    remembered: str = ""   # the name the user taught that this step came from, if any
    follow: int = 0        # after this step's page is there, open its nth result ("play X" = search X, then the first)
    recipe: tuple = ()     # a known task: its action lines, run in order with nothing to decide
    repeat: bool = False   # said with "until I tell you to stop": the line runs again and again (runtime/repetition.py)
    control: routing.Request | None = None
    reference: references.Reference | None = None
    is_unplaced: bool = False                      # a web search or a note whose request names no place for it
    is_early: bool = False                         # a known task that may run before the sentence ends
    needs: str = ""                                # what the screen has to show for it (runtime/writtenhere.py)
    is_media: bool = False                         # what is played is a song or a video, never a game

    @property
    def outcome(self) -> str | None:
        """What tells two readings of a ready step apart, or None while it is not ready."""
        if self.status != READY:
            return None
        return "@recipe " + "; ".join(self.recipe) if self.recipe else self.line


def _is_math_framing(p: _Pack, text: str) -> bool:
    """Whether these words only frame a calculation and ask for no other action."""
    tokens = [L.fold(token) for token in _TOKEN.findall(text)]
    position = 0
    while position < len(tokens):
        width = _starts(tokens, position, p.fillers)
        if not width:
            width = _starts(tokens, position, p.math_lead_in)
        if not width and tokens[position] in p.math_articles:
            width = 1
        if not width:
            return False
        position += width
    return True


def default_browser() -> str | None:
    """The default browser's bundle path (or the app named by AIRFLOW_BROWSER, e.g. for a benchmark
    that must not open tabs in the browser the user works in)."""
    forced = environment.variable("BROWSER")
    if forced:
        hit = apps.resolve(forced)
        if hit is not None:
            return hit[0]

    from .host import appcatalog
    catalog = appcatalog.current()
    if catalog is not None:
        return catalog.default_browser()

    from .host import current
    try:
        return current().apps.default_browser()
    except NotImplementedError:
        return None


def _app_line(path: str) -> str:
    return f'open_app "{os.path.basename(path)[:-4]}"'


def _opened_browser(line: str | None, browser: str | None) -> bool:
    """Identify browsers from the system default and the catalog."""
    m = re.match(r'open_app "(.+)"$', line or "")
    if not m:
        return False
    name = L.fold(m.group(1))
    if browser and L.fold(os.path.basename(browser)[:-4]) == name:
        return True
    return name in config()["browser_apps"]


class Router:
    def __init__(self, memory=None, apps_index=None, apps_resolve=None, is_folder=None):
        self._packs: dict[str, _Pack] = {}
        self._commands: dict[str, commandwords.CommandWords] = {}
        self._memory = memory
        self._memory_hit: str | None = None
        self.browser_path = default_browser
        self._apps_index = apps_index or apps.index
        self._apps_resolve = apps_resolve or apps.resolve
        self._is_folder = is_folder or os.path.isdir

    def pack(self, code: str) -> _Pack:
        if code not in self._packs:
            source = PackSource(
                data=L.load(code).fast or {},
                scroll={code: L.document(code).get("scroll") or scroll_phrases().get(code)},
                controls=routing.phrases(code),
                expand_folder=os.path.expanduser,
            )
            self._packs[code] = _Pack(code, source)
        return self._packs[code]

    def commands(self, code: str) -> commandwords.CommandWords:
        """The everyday commands of a language, read once."""
        if code not in self._commands:
            self._commands[code] = commandwords.build(self.pack(code))
        return self._commands[code]

    @staticmethod
    def _site_in_range(folded: list[str], start: int, end: int) -> tuple[int, int, str] | None:
        return searchgrammar.site_in_range(folded, start, end, config()["search_roots"])

    @staticmethod
    def _open_request(p: _Pack, tok: list[str], start: int) -> tuple[int, str] | None:
        return searchgrammar.open_request(p, tok, start)

    @staticmethod
    def _wanted_open(p: _Pack, tok: list[str], start: int) -> tuple[int, str] | None:
        return searchgrammar.wanted_open(p, tok, start)

    @staticmethod
    def _starts_verb(p: _Pack, tokens: list[str], start: int, end: int) -> bool:
        """Whether a verb phrase begins at this position within the clause."""
        return p.verb_index.starts_within(tokens, start, end)

    @staticmethod
    def _verb(p: _Pack, tok: list[str], start: int) -> tuple[str, int]:
        return searchgrammar.verb(p, tok, start)

    def _leading_site(self, p: _Pack, tokens: list[str], start: int, end: int) -> tuple[int, str] | None:
        """(length, url) for a site named at the start of these words, with its joining particle."""
        offset = 1 if start < end and tokens[start] in p.search_particles else 0
        site_start = start + offset
        if site_start >= end:
            return None
        best: tuple[int, str] | None = None
        for parts, url, _ in config()["search_roots"].get(tokens[site_start], ()):
            size = len(parts)
            if site_start + size > end or tuple(tokens[site_start:site_start + size]) != parts:
                continue
            if best is None or size > best[0]:
                best = (size, url)
        if best is None:
            return None
        return offset + best[0], best[1]

    def _is_site_phrase(self, p: _Pack, tokens: list[str], start: int, end: int) -> bool:
        """Whether these words only name a site (and its joining particle)."""
        site = self._leading_site(p, tokens, start, end)

        return site is not None and start + site[0] == end

    @staticmethod
    def _is_video_clause(p: _Pack, tokens: list[str]) -> bool:
        return searchgrammar.is_video_clause(p, tokens)

    def clauses(self, text: str, code: str) -> list[tuple[str, int, list[str], list[str], str]]:
        """[(intent, verb length, folded tokens, raw tokens, text after the verb)] in spoken order."""
        p = self.pack(code)
        search_roots = config()["search_roots"]
        found = list(_TOKEN.finditer(text))
        raw = [m.group(0) for m in found]
        tok = [L.fold(t) for t in raw]
        quoted_ranges = quoted.find_spans(text)
        in_quotation = [quoted.is_inside(quoted_ranges, match.start(), match.end()) for match in found]
        # a token right after a pause the speech model wrote down (". " or ", ")
        after_pause = [i > 0 and bool(re.search(r"[.,;!?]", text[found[i - 1].end():found[i].start()])) for i in range(len(found))]
        parts: list[tuple[int, int]] = []
        start = i = 0
        while i < len(tok):
            n = _starts(tok, i, p.fillers)
            if n:
                i += n
                continue
            n = _starts(tok, i, p.conj) if i > start else 0
            if n and i + n < len(tok) and all(in_quotation[j] for j in range(i, i + n)):
                i += n
                continue
            if (n and i + n < len(tok)
                    and searchgrammar.keeps_search_conjunction(p, tok, start, i, n, search_roots)):
                i += n
                continue
            continues_scroll = (n > 0 and i + n < len(tok)
                                and self._only_scroll_prefix(p, tok[start:i])
                                and clausewords.starts_scroll(p, tok[i + n:]))
            if n and i + n < len(tok) and not continues_scroll:
                parts.append((start, i))
                start = i = i + n
            elif i > start and after_pause[i] and not in_quotation[i] \
                    and (self._starts_verb(p, tok, i, len(tok)) or clausewords.starts_scroll(p, tok[i:])
                         or clausewords.starts_window(p, tok[i:])
                         or clausewords.starts_player(p, tok[i:])) \
                    and not self._only_fillers(p, tok[start:i]) \
                    and not self._only_scroll_prefix(p, tok[start:i]) \
                    and not self._is_site_phrase(p, tok, start, i):
                # a new sentence that starts with a verb ("che, abrí ..." is still one clause),
                # or with a scroll phrase that no verb announces ("más abajo")
                parts.append((start, i))
                start = i
                i += 1
            else:
                i += 1
        parts.append((start, len(tok)))
        out: list = []
        for a, b in parts:
            while (a < b and (n := _starts(tok, a, p.fillers)) and not p.task_openings.width_at(tok, a)
                   and not p.controls.press_prefix(tuple(tok[a:b]))):
                a += n
            if a >= b and len(parts) > 1:
                continue
            if a < b and in_quotation[a]:
                continue
            site = self._leading_site(p, tok, a, b)
            verb_after_site = (site is not None
                               and not self._starts_verb(p, tok, a, b)
                               and self._starts_verb(p, tok, a + site[0], b))
            verb_at = a + site[0] if verb_after_site else a
            intent, vlen = self._verb(p, tok[:b], verb_at)
            vlen += verb_at - a
            if intent == "none" and a < b and verb_at == a:
                # The verb as a speech recogniser can leave it ("abr la calculadora", "habrí notas"):
                # one letter missing, added or changed still names the verb, where a verb is expected.
                near = p.verb_index.find_near(tok[a], _near)
                if near is not None:
                    intent, vlen = near, 1
            leading_site = ""
            if intent in ("none", "other") and a < b:
                noun = searchgrammar.search_noun(p, tok, raw, a, b, search_roots)
                if noun is not None:
                    intent = "search"
                    vlen, leading_site = noun
            names_a_result = any(token in p.ordinals or token in p.play_controls for token in tok[a:b])
            direction, longer = clausewords.scroll(p, tok[a:b])
            if direction is not None or longer:
                intent, vlen = "scroll", 0                   # "andá abajo de todo" is not an `open`
            side, wider = clausewords.window(p, tok[a:b])
            if side is not None or (wider and not names_a_result):
                intent, vlen = "window", 0
            control, more = clausewords.player(p, tok[a:b])
            if (control is not None or (more and not names_a_result)) and intent not in ("scroll", "window"):
                intent, vlen = "player", 0                   # a video page's own control, where one is in front
            switch = appswitch.width_after_courtesy(p, tok[a:b], p.switch_verbs)
            if switch and appswitch.is_a_known_place(p, self._clean(p, tok[a + switch:b]), self._apps_index()):
                intent, vlen = "open", switch                # "pasá a Notas": only a name that is there, never a guess
            if intent == "none" and not (out and out[-1][0] in ("search", "play")) and (
                    self.commands(p.code).find(tok[a:b]).command or self._app_closed(p, tok[a:b])):
                intent, vlen = "command", 0                  # "... and silence" after a search is what is searched for
            if intent == "none" and out and out[-1][0] in ("search", "play") and searchgrammar.is_order(p, tok, a):
                intent, vlen = "other", 1                    # "... and book it" is done with what was found
            if out and (intent == "none" or (intent == "other" and self._is_video_clause(p, out[-1][2])
                                             and not (names_a_result or searchgrammar.is_order(p, tok, a)))):
                pi, pv, pt, pr, pa = out[-1]
                lo = a - 1 if a > 0 else a
                merged_after = (quoted.include_quotation(text, found[lo].start(), found[b - 1].end())
                                if b > lo else "")
                out[-1] = (pi, pv, pt + tok[lo:b], pr + raw[lo:b],
                           (pa + " " + merged_after).strip() if b > lo else pa)
                continue
            rest_after = (quoted.include_quotation(text, found[a + vlen].start(), found[b - 1].end())
                          if a + vlen < b else "")
            after = f"{leading_site} {rest_after}" if leading_site and rest_after else rest_after
            out.append((intent, vlen, tok[a:b], raw[a:b], after))
        return out

    @staticmethod
    def _only_fillers(p: _Pack, toks: list[str]) -> bool:
        i = 0
        while i < len(toks):
            n = _starts(toks, i, p.fillers)
            if not n:
                return False
            i += n
        return True

    @staticmethod
    def _only_scroll_prefix(p: _Pack, toks: list[str]) -> bool:
        """Whether these words are only a courtesy prefix of a scroll request."""
        words = _content(toks, p.fillers, p.articles)
        return bool(words) and any(words == phrase for phrase in p.scroll_grammar.prefixes)

    @staticmethod
    def _whole_player(p: _Pack, clauses: list) -> str | None:
        """The player control a whole one-clause request asks for, or None."""
        if len(clauses) != 1 or clauses[0][0] != "player":
            return None
        control, _ = clausewords.player(p, clauses[0][2])
        return control

    def _clean(self, p: _Pack, tok: list[str]) -> list[str]:
        """The words that name the target: possessive markers, generic page phrases, request
        qualifiers, leading articles, generic head nouns and trailing fillers gone."""
        tok = [_POSSESSIVE.sub("", token) for token in tok]
        tok = _strip_phrases(tok, p.page_words)
        tok = _strip_phrases(tok, p.target_noise)
        while tok and tok[0] in p.articles:
            tok = tok[1:]
        tok = without_app_words(p, tok, self._apps_index())
        while tok and tok[0] in p.articles:
            tok = tok[1:]
        while tok and (n := _ends(tok, p.fillers)):
            tok = tok[:-n]
        return tok

    @staticmethod
    def _site_named(folded: list[str]) -> tuple[int, int, str] | None:
        """(start, length, url) for the longest known site named in these words, when we know
        how to search it; None otherwise."""
        best: tuple[int, int, str] | None = None
        for name, url in config()["sites"].items():
            parts = name.split()
            n = len(parts)
            for i in range(len(folded) - n + 1):
                if folded[i:i + n] == parts and site_search_url(url, "q"):
                    if best is None or n > best[1]:
                        best = (i, n, url)
                    break
        return best

    def _trailing_search(self, p: _Pack, text: str) -> tuple[str, str] | None:
        """The query and site URL when a trailing directive asks to look the preceding text up."""
        found = list(_TOKEN.finditer(text))
        if len(found) < 2:
            return None
        tok = [L.fold(m.group(0)) for m in found]
        quoted_ranges = quoted.find_spans(text)
        in_quotation = [quoted.is_inside(quoted_ranges, match.start(), match.end()) for match in found]
        for i in range(len(tok) - 1, -1, -1):
            length = _starts(tok, i, p.search_suffixes)
            if not length or i + length >= len(tok):
                continue
            if any(in_quotation[j] for j in range(i, len(tok))):
                continue
            site = Router._site_named(tok[i + length:])
            if site is None or site[0] != 0 or site[1] != len(tok) - i - length:
                continue
            before = text[:found[i].start()]
            if self._dictates(p, tok[:i]):
                continue
            query_text = playback.strip_question_frame(p, before)
            query_words = quoted.strip_quotation_marks(query_text.split())
            query, _ = playback.query(p, query_words, True, literal=bool(quoted.find_spans(query_text)))
            if not query:
                continue
            if quoted.has_quotation(before):
                continue
            return query, site[2]

        return None

    @staticmethod
    def _dictates(p: _Pack, tokens: list[str]) -> bool:
        """Whether these folded words open a recipe whose free text is dictated to the end."""
        start = 0
        while start < len(tokens) and (width := _starts(tokens, start, p.fillers)):
            start += width

        return any(free and words and not tail and tuple(tokens[start:start + len(words)]) == words
                   for words, free, _lines, tail in p.recipes)

    @staticmethod
    def _site_with(p: _Pack, folded: list[str]) -> tuple[int, int, str] | None:
        """(start, length, url) for the longest known site named in these words that keeps people
        or accounts (data/sites.yaml: people / handle), joined by a search particle; None otherwise."""
        best: tuple[int, int, str] | None = None
        for name, url in config()["sites"].items():
            if not (_site_address(url, "people") or _site_address(url, "handle")):
                continue
            parts = name.split()
            n = len(parts)
            for i in range(len(folded) - n + 1):
                if folded[i:i + n] != parts:
                    continue
                before = i > 0 and folded[i - 1] in p.search_particles
                after_ = i + n < len(folded) and folded[i + n] in p.search_particles
                if not (before or after_):
                    continue
                if best is None or n > best[1]:
                    best = (i, n, url)
                break
        return best

    @staticmethod
    def _explicit_handle_indices(p: _Pack, raws: list[str], after: str, vlen: int) -> set[int]:
        """Positions of words that an explicit handle marker ("@name", "arroba name") names."""
        after_matches = list(_TOKEN.finditer(after))
        offset = len(after_matches) - (len(raws) - vlen)
        handle_spans = [match.span(1) for match in _AT_HANDLE.finditer(after)]
        marked: set[int] = set()
        for index in range(vlen, len(raws)):
            match_position = offset + index - vlen
            if not 0 <= match_position < len(after_matches):
                continue
            start = after_matches[match_position].start()
            if any(begin <= start < end for begin, end in handle_spans):
                marked.add(index)
            elif index > 0 and L.fold(raws[index - 1]) in p.people_at_words:
                marked.add(index)

        return marked

    @staticmethod
    def _any_site(folded: list[str]) -> bool:
        """Whether any known site's name appears in these words."""
        for name in config()["sites"]:
            parts = name.split()
            n = len(parts)
            if any(folded[i:i + n] == parts for i in range(len(folded) - n + 1)):
                return True
        return False

    @staticmethod
    def _people_name(p: _Pack, raws: list[str], skip: set[int]) -> list[str]:
        """The words that name the person: the verb, the people noun, the site's name and the
        joining words (articles and particles) gone, wherever they sit in the clause."""
        out = [raws[i] for i in range(len(raws))
               if i not in skip and L.fold(raws[i]) not in p.articles and L.fold(raws[i]) not in p.search_particles]
        return [w for w in (_POSSESSIVE.sub("", word) for word in out) if w]

    def _people_address(self, p: _Pack, words: list[str], url: str) -> str | None:
        """The address of the profile, account or channel these words name, or None when the site
        keeps no such address or a handle has characters an account name never has."""
        folded = [L.fold(w) for w in words]
        at = next((i for i, w in enumerate(folded) if w in p.people_at_words), None)
        if at is not None and at + 1 < len(words):
            handle = words[at + 1]
        elif len(words) == 1:
            handle = words[0]
        else:
            handle = ""
        if handle:
            return site_handle_url(url, handle) if _HANDLE.match(handle) else None
        return site_people_url(url, " ".join(words))

    @staticmethod
    def _has_people_evidence(p: _Pack, raws: list[str], after: str, intent: str,
                             found: tuple[int, int, str] | None, personal: bool) -> bool:
        """Whether the clause positively asks to look someone up, not merely names an account or a
        user. A site named with its joining particle, a search verb, a personal particle, a handle
        or a possessive name is evidence; a people noun alone is not."""
        if found is not None or personal or intent == "search":
            return True
        if re.search(r"(?<!\w)@\w", after):
            return True
        if any(L.fold(word) in p.people_at_words for word in raws):
            return True
        return any(_POSSESSIVE.search(word) for word in raws)

    def _people_step(self, p: _Pack, toks: list[str], raws: list[str], vlen: int, after: str,
                     site: str | None, closed: bool, intent: str) -> tuple[str, str | None] | None:
        """(status, line) for a clause that asks for someone's profile, account or channel on a
        site (data/sites.yaml: people / handle), or None when the clause is not such a request."""
        folded = [L.fold(t) for t in toks]
        noun = next((i for i, t in enumerate(folded) if t in p.people_words), None)
        said = _TOKEN.findall(after)
        personal = bool(said) and L.fold(said[0]) in p.people_particles
        if noun is None and not personal:
            return None
        handles = self._explicit_handle_indices(p, raws, after, vlen)
        site_words = ["" if index in handles else word for index, word in enumerate(folded)]
        found = self._site_with(p, site_words)
        if found is None and self._any_site(site_words):
            return None                # a site is named without a joining particle: the page in front is not it
        url = found[2] if found else site
        if not url:
            return None
        if not self._has_people_evidence(p, raws, after, intent, found, personal):
            return None
        skip = set(range(vlen)) | ({noun} if noun is not None else set())
        if found is not None:
            skip.update(range(found[0], found[0] + found[1]))
        words = self._people_name(p, raws, skip)
        if not words or (noun is None and len(words) < 2):
            return None
        address = self._people_address(p, words, url)
        if not address:
            return None
        return (READY, f'open_url "{address}"') if closed else (WAIT, None)

    @staticmethod
    def _has_longer_name(name: str, installed: dict[str, str]) -> bool:
        """Whether an installed app or known site starts with this name and has more words."""
        if any(key.startswith(name + " ") for key in installed):
            return True
        return any(key.startswith(name + " ") for key in config()["sites"])

    def _target(self, p: _Pack, tok: list[str], closed: bool) -> tuple[str, str | None]:
        """(status, line) for what an `open` clause names."""
        self._memory_hit = None
        tok = self._clean(p, tok)
        if not tok or self._nth(p, tok):
            return (BRAIN if closed else WAIT), None
        name = " ".join(tok)
        if self._memory is not None:                          # a taught preference wins over everything
            line = self._memory.resolve(name, p.code)
            if line:
                if closed or not self._has_longer_name(name, self._apps_index()):
                    self._memory_hit = name
                    return READY, line
                return WAIT, None
        idx = self._apps_index()
        if name in idx:
            pending = not closed and self._has_longer_name(name, idx)
            return (WAIT, None) if pending else (READY, _app_line(idx[name]))
        core = " ".join(t for t in tok if t not in p.articles and t not in p.folder_words)
        if core in p.folders and tok[-1] not in p.articles and self._is_folder(p.folders[core]):
            return READY, f'open_path "{p.folders[core]}"'
        if name in p.aliases:
            target = p.aliases[name]
            if target == "@browser":
                b = self.browser_path()
                return (READY, _app_line(b)) if b else (BRAIN, None)
            if L.fold(target) in idx:
                return READY, _app_line(idx[L.fold(target)])
        sites = config()["sites"]
        if name in sites:
            compact = "".join(tok)
            if not closed and any(k.startswith(name + " ") for k in sites):
                return WAIT, None
            if compact in idx and sites.get(compact) == sites[name]:
                return READY, _app_line(idx[compact])
            return READY, f'open_url "{sites[name]}"'
        if not closed:
            return WAIT, None
        if url := address_of(p, tok):
            return READY, f'open_url "{url}"'
        if search := aboutsearch.site_topic_search(p, tok, _SITES):
            return READY, f'open_url "{search}"'
        if path := application_after_filler(p, tok, idx):
            return READY, _app_line(path)
        if haste := _ends(tok, p.trailing_noise):
            return self._target(p, tok[:-haste], closed)
        return self._approximate(name, idx, sites) if len(name) >= 5 else (BRAIN, None)

    def _approximate(self, name: str, installed: dict[str, str], sites: dict[str, str]) -> tuple[str, str | None]:
        """Only suggest a correction with a clear lead across both catalogs."""
        cutoff, margin = 0.85, 0.04
        candidates = difflib.get_close_matches(name, installed.keys() | sites.keys(), n=len(installed) + len(sites),
                                               cutoff=cutoff - margin)
        if not candidates:
            return BRAIN, None

        best = difflib.SequenceMatcher(None, candidates[0], name).ratio()
        if best < cutoff:
            return BRAIN, None

        near = [key for key in candidates if best - difflib.SequenceMatcher(None, key, name).ratio() < margin]
        addresses = {sites[key] for key in near if key in sites}
        paths = {installed[key] for key in near if key in installed}
        if len(addresses) + len(paths) != 1:
            return BRAIN, None
        if addresses:
            return READY, f'open_url "{addresses.pop()}"'

        hit = self._apps_resolve(name, cutoff=cutoff, prefix=False)
        if hit and hit[0] in paths:
            return READY, _app_line(hit[0])
        return BRAIN, None

    @staticmethod
    def _nth(p: _Pack, words: list[str]) -> int:
        """Which of the results on screen the words ask for, or 0 when they ask for none."""
        rest = [t for t in words if t not in p.articles]
        while len(rest) > 1 and (said_after := _ends(rest, p.target_noise) or _ends(rest, p.fillers)):
            rest = rest[:-said_after]
        if rest and rest[0] in p.ordinals and all(t in p.result_words or t in p.newest_first for t in rest[1:]):
            nth = p.ordinals[rest[0]]
            return 0 if nth < 0 and p.newest_first.intersection(rest) else nth      # the last message: which end is it?
        return 0

    def _scroll_step(self, p: _Pack, tok: list[str], closed: bool, quiet: bool = False) -> tuple[str, str | None]:
        """(status, line) for a scroll clause. Ready the moment its words are one whole phrase,
        like an app name; a clause that names no direction takes the default once it is closed."""
        direction, longer = clausewords.scroll(p, tok)
        if direction is None:
            default = config().get("scroll", {}).get("default_direction") if closed else None
            if default and p.bare_scroll.match(_content(tok, p.fillers, p.articles)):
                return READY, f"scroll {default}"
            return (BRAIN if closed else WAIT), None
        longer = longer or self.commands(p.code).find(tok).can_become_another       # "bajá un poco ... el brillo"
        if longer and not (closed or quiet):
            return WAIT, None
        return READY, f"scroll {direction}"

    def _window_step(self, p: _Pack, tok: list[str], closed: bool) -> tuple[str, str | None]:
        """(status, line) for a window clause, the way a scroll clause is decided: ready when its
        words are one whole phrase; the beginning of a longer one waits for a close."""
        side, longer = clausewords.window(p, tok)
        if side is None:
            return (BRAIN if closed else WAIT), None
        if longer and not closed:
            return WAIT, None
        return READY, f"window {side}"

    def resolve(self, words: str, code: str) -> str | None:
        """The action line for a spoken name, ignoring what the user has taught: this is what a
        taught name is made to point at."""
        p = self.pack(code)
        memory, self._memory = self._memory, None
        try:
            status, line = self._target(p, [L.fold(t) for t in _TOKEN.findall(words)], True)
        finally:
            self._memory = memory
        return line if status == READY else None

    def is_repeat(self, text: str, code: str) -> bool:
        """Whether the whole request asks for the one before it to be done again ("otra vez",
        "again"): the pack's repeat_words, with fillers before or after them.

        Try the detected language and the fallback languages for short requests.
        """
        toks = [L.fold(t) for t in _TOKEN.findall(text)]
        if not toks:
            return False
        return any(self._repeat_in(self.pack(other), toks) for other in (code, *L.fallbacks()))

    def _repeat_in(self, p: _Pack, toks: list[str]) -> bool:
        """Whether these folded words are one of this pack's repeat phrases, fillers aside."""
        start = 0
        while start < len(toks) and (n := _starts(toks, start, p.fillers)):
            start += n
        rest = toks[start:]
        return any(tuple(rest[:len(phrase)]) == phrase and self._only_fillers(p, rest[len(phrase):])
                   for phrase in p.repeat)

    def point_shape(self, text: str, code: str) -> str | None:
        """Find a request for a mark, including speech in a fallback language."""
        toks = [L.fold(t) for t in _TOKEN.findall(text)]
        if not toks:
            return None
        for other in (code, *[c for c in L.fallbacks() if c != code]):
            shape = self._point_in(self.pack(other), toks)
            if shape is not None:
                return shape
        return None

    @staticmethod
    def _point_in(p: _Pack, toks: list[str]) -> str | None:
        """The shape these words ask for: a highlight word wins over a pointing one."""
        for shape in ("highlight", "arrow"):
            for phrase in p.point.get(shape, ()):
                if any(tuple(toks[i:i + len(phrase)]) == phrase for i in range(len(toks) - len(phrase) + 1)):
                    return shape
        return None

    def understood(self, text: str, code: str) -> bool:
        """Keep recognized commands and refusals when comparing alternative transcripts."""
        resolved, clauses = self._language_and_clauses(text, code)
        if clauses and (clauses[0][0] != "none" or self.pack(resolved).task_openings.width_at(clauses[0][2], 0)):
            return True
        return negation.guard(text, code).holds or parse_goal(text, code) is not None

    def language(self, text: str, code: str) -> str:
        """The language whose pack understands the command's verb: the detected one, else the first that does."""
        resolved_code, _ = self._language_and_clauses(text, code)
        return resolved_code

    def _language_and_clauses(
        self, text: str, code: str
    ) -> tuple[str, list[tuple[str, int, list[str], list[str], str]]]:
        """The language for the command and the clauses already parsed with its pack."""
        clauses = self.clauses(text, code)
        if not clauses or clauses[0][0] != "none" or self.pack(code).starts_task(clauses[0][2]):
            return code, clauses
        for other in L.fallbacks():
            if other != code:
                other_clauses = self.clauses(text, other)
                if other_clauses and other_clauses[0][0] != "none":
                    return other, other_clauses
        return code, clauses

    def task_like(self, text: str, code: str) -> bool:
        """Recognize whole requests while keeping reasoning verbs inside subjects literal."""
        resolved, clauses = self._language_and_clauses(text, code)
        p = self.pack(resolved)
        tok = [L.fold(t) for t in _TOKEN.findall(text)]
        asks = any(clause[0] == "ask" or p.task_openings.width_at(clause[2], 0) for clause in clauses)
        is_marked = any(pack.task_markers.occurs_in(tok) for pack in (p, self.pack(code)))
        return asks or is_marked or routing.activity_like(text, resolved)

    def account_like(self, text: str, code: str) -> bool:
        """Keep account creation and sign-in together as a single request."""
        p = self.pack(self.language(text, code))
        tok = [L.fold(t) for t in _TOKEN.findall(text)]
        return p.account_words.occurs_in(tok)

    @staticmethod
    def _results_page(steps: list, site: str | None) -> str | None:
        """The page of results a clause speaks about: the one the clause before it opens, else
        the one that was in front when the command began."""
        if steps and steps[-1].status == READY and (steps[-1].line or "").startswith('open_url "'):
            return steps[-1].line[len('open_url "'):-1]
        return site if not steps else None

    def remembers(self, text: str, code: str) -> bool:
        """Whether this request names a place that stays where it is (a profile, an account, the
        settings: the pack's remember_words), so that where it ended can be gone to directly the
        next time. "The latest video" or "the first result" end somewhere else every day."""
        p = self.pack(self.language(text, code))
        return any(L.fold(t) in p.remember_words for t in _TOKEN.findall(text))

    def is_task(self, steps: list, text: str, code: str) -> bool:
        """A whole request is a task when what the rules cannot resolve is task-like, or is more
        than one clause (one step on one screen is the selector's; a sequence needs a plan)."""
        open_steps = [s for s in steps if s.status != READY]
        if any(step.intent == "goal" for step in steps) or (open_steps and awaited.depends_on_a_condition(text, code)):
            return True         # neither a rule nor a choice among names can check a condition
        if any(step.control for step in steps):
            return False
        return bool(open_steps) and (len(open_steps) >= 2 or any(
            s.intent == "ask" or (not s.ordinal and self.task_like(s.text, code)) or self.account_like(s.text, code)
            for s in open_steps))

    def _recipe(self, p: _Pack, text: str) -> tuple | None:
        found = list(_TOKEN.finditer(text))
        tok = [L.fold(m.group(0)) for m in found]
        a = 0
        while a < len(tok) and (n := _starts(tok, a, p.fillers)):
            a += n
        quoted_ranges = quoted.find_spans(text)
        if a < len(found) and quoted.is_inside(quoted_ranges, found[a].start(), found[a].end()):
            return None
        for words, free, lines, tail in p.recipes:
            if tuple(tok[a:a + len(words)]) != words:
                continue
            rest = tok[a + len(words):]
            if tail:                                   # the phrase goes on after the free text
                if len(rest) <= len(tail) or tuple(rest[-len(tail):]) != tail or rest[0] in p.definite_articles:
                    continue
                rest = rest[:-len(tail)]
                end = found[a + len(words) + len(rest) - 1].end()
            else:
                end = len(text)
            if free and rest:
                said = text[found[a + len(words)].start():end].strip(" .,;!?")
                return tuple(line.replace("{text}", said.replace('"', "'")) for line in lines)
            if not free and (not rest or self._only_fillers(p, rest)):
                return lines
        return None

    def _command_lines(self, command: commandwords.Command, is_page: bool, is_last: bool) -> tuple[str, ...]:
        """The action lines of an everyday command said here, or none when it cannot be carried out by rule."""
        lines = command.lines_in(is_page)
        if not lines or not lines[0].startswith(commandwords.OPENS_AN_APP):
            return lines
        path = self._apps_index().get(lines[0].removeprefix(commandwords.OPENS_AN_APP)) if is_last else None
        return (_app_line(path), *lines[1:]) if path else ()

    def _app_closed(self, p: _Pack, tok: list[str]) -> tuple[str, ...]:
        """The lines that close the app these words name, wherever it is, or none."""
        width = appswitch.width_after_courtesy(p, tok, p.quit_verbs)
        path = appswitch.app_to_quit(p, self._clean(p, tok[width:]), self._apps_index()) if width else None
        return (_app_line(path), "key cmd+q") if path else ()

    def _math(self, p: _Pack, text: str, code: str, site: str | None) -> list[Step] | None:
        """Resolve an arithmetic request and its optional destination."""
        from . import mathrule
        m = mathrule.find(text, p.math, str(p.math.get("decimal") or ".")) if p.math else None
        if m is None:
            return None
        said = text[len(m.prefix):].strip()
        before = m.prefix.strip(" ,.;:¿¡")
        joins = {w for phrase in p.conj for w in phrase}
        while before and L.fold(before.rsplit(None, 1)[-1]) in joins:           # "... and", "... y después"
            before = before.rsplit(None, 1)[0].strip(" ,.;:¿¡") if " " in before else ""
        if _is_math_framing(p, before):
            before = ""
        steps = self.parse(before, code, final=True, site=site) if before else []
        path = self._apps_index().get(p.math["application"]) if steps or m.in_app else None
        opens = _app_line(path) if path else None
        if m.in_app and not opens:
            return [Step(0, "math", BRAIN, None, text)]
        calculator = bool(steps and opens) and steps[-1].line == opens and all(s.status == READY for s in steps)
        if steps and not calculator:
            return None                               # something else is asked before it: the usual way
        answer = 'answer "' + m.said.replace('"', "'") + '"'
        if calculator or m.in_app:
            lines = (() if calculator else (opens,)) + ("key escape", "key escape", f'type "{m.typed}"', answer)
        else:
            lines = (answer,)
        return steps + [Step(len(steps), "math", READY, None, said, recipe=lines)]

    def parse(self, text: str, code: str, final: bool = False, quiet_ms: float = 0.0, site: str | None = None) -> list[Step]:
        """Route an utterance, keeping context-dependent searches intact until speech ends."""
        if parse_goal(text, code) is not None or routing.phrases(code).is_interactive(text):
            return [Step(0, "goal", BRAIN if final else WAIT, None, text)]
        parts = routing.split_open_and_activity(text, code) if final else None
        if parts and not self.commands(code).find([L.fold(token) for token in _TOKEN.findall(parts[1])]).command:
            opened = self.parse(parts[0], code, final=True, site=site)
            return [*opened, Step(len(opened), "task", BRAIN, None, parts[1])]
        resolved, clauses = self._language_and_clauses(text, code)
        steps = self._parse(text, resolved, final, quiet_ms, site, clauses=clauses, spoken=code)
        return [self._repeating(step, resolved, site, final or step.index < len(steps) - 1) for step in steps]

    def _repeating(self, step: Step, code: str, site: str | None, closed: bool) -> Step:
        rest = without_until(step.text.split(), self.pack(code).until)
        if rest is None:
            return step

        said = " ".join(rest)
        settings = config().get("repeat") or {}
        resolved = self._parse(said, code, closed, 0.0, site)
        if len(resolved) != 1 or resolved[0].status != READY or (resolved[0].recipe and not closed):
            return step

        line = repeatable_line(resolved[0].recipe or (resolved[0].line,), settings.get("lines") or ())
        if line is None:
            return step

        return Step(step.index, resolved[0].intent, READY, line, said, repeat=True)

    def _parse(
        self,
        text: str,
        code: str,
        final: bool,
        quiet_ms: float,
        site: str | None,
        clauses: list[tuple[str, int, list[str], list[str], str]] | None = None,
        spoken: str | None = None,
    ) -> list[Step]:
        p = self.pack(code)
        context = playback.PlaybackContext(p, _SITES)
        if not final and self._dictates(p, [L.fold(token) for token in _TOKEN.findall(text)]):
            return [Step(0, "none", WAIT, None, text)]
        cl = self.clauses(text, code) if clauses is None else clauses
        requests = [visible.request(tokens, spoken or code, p) or p.controls.request(_control_words(p, tokens))
                    for _, _, tokens, _, _ in cl]
        has_control_request = len(cl) == 1 and bool(requests[0])
        if final and not has_control_request:
            control = self._whole_player(p, cl)
            if control and player_key(site, control):
                return [Step(0, "player", READY, _player_line(control), text)]
            lines = self._recipe(p, text)
            if lines and lines[0] == commandwords.SEARCHES_THE_PAGE and len(cl) > 1:
                lines = None                          # "search the page for shoes and open Notes": two requests
            if lines and lines[0].startswith("@app "):
                path = self._apps_index().get(lines[0][5:])
                if not path:
                    return [Step(0, "recipe", BRAIN, None, text)]
                lines = (_app_line(path), *lines[1:])
            if lines:
                return [Step(0, "recipe", READY, None, text, recipe=lines, is_unplaced=jotted.is_jotted(p, text))]
        if final and (lines := dictation.written(p, text, len(cl))):
            needs = "send" if dictation.is_sent(p, text) else "text"
            return [Step(0, "recipe", READY, None, text, recipe=lines, needs=needs)]
        if reference := references.detect(p, cl, text):
            return [Step(0, "reference", BRAIN if final else WAIT, None, text, reference=reference)]
        if final:
            trailing = self._trailing_search(p, text)
            if trailing is not None:
                query, url = trailing
                line = site_search_url(url, query, code)
                if line:
                    return [Step(0, "search", READY, f'open_url "{line}"', text)]
            if not has_control_request:
                sums = self._math(p, text, code, site)
                if sums:
                    return sums
        soft, grown = quiet_ms >= config().get("soft_close_ms", 160), quiet_ms >= commandwords.grown_close_ms()
        steps: list[Step] = []
        opened = False                       # an earlier clause of this command opened something
        browser = False                      # ... and what it opened was a browser
        for i, (intent, vlen, tok, raw, after) in enumerate(cl):
            last = i == len(cl) - 1
            closed = final or not last
            said = quoted.as_written(text, _TOKEN, raw)
            is_unfinished = intent == "scroll" and closed and self._scroll_step(p, tok, closed)[0] == BRAIN
            if is_unfinished and self._verb(p, tok, 0)[0] == "open":
                intent, vlen = self._verb(p, tok, 0)          # "andá al inicio" that never got to "de la página"
            prefix = self._leading_site(p, tok, 0, min(vlen, len(tok))) if vlen else None
            leading_site = prefix[1] if prefix and prefix[0] < vlen else None
            if (intent == "other" and playback.matches_media_verb(p, tok[:vlen])
                    and playback.media_request(context, tok[vlen:], allow_site=True)):
                intent = "play"
            elif intent == "open" and playback.media_request(context, tok[vlen:]):
                intent = "play"
            ordinal_request = intent == "other" and self._nth(p, tok[vlen:])
            control = clausewords.player(p, tok)[0] if intent == "player" else None
            is_moved = ((intent == "scroll" and clausewords.scroll(p, tok)[0])
                        or (intent == "window" and clausewords.window(p, tok)[0]))
            named = requests[i] is not None and requests[i].target in _ON_SCREEN_FIRST
            if not is_moved and not named and not (control and player_key(site, control)):
                heard = self.commands(code).find(tok)
                if heard.command and player_key(site, heard.command.player):
                    steps.append(Step(i, "player", READY, _player_line(heard.command.player), said))
                    continue
                lines = (self._command_lines(heard.command, bool(site or browser), last) if heard.command
                         else self._app_closed(p, tok))
                if lines and (closed or grown or not heard.can_become_another):
                    is_early, needs = (heard.command.is_early, heard.command.needs) if heard.command else (False, "")
                    steps.append(Step(i, "recipe", READY, None, said, recipe=lines, is_early=is_early, needs=needs))
                    if commandwords.leaves_the_page(lines, bool(site)):
                        site, browser = None, True
                    continue
                if lines or intent == "command":
                    steps.append(Step(i, "none", BRAIN if closed else WAIT, None, said))
                    continue
            if requests[i] is not None and not ordinal_request:
                closing = self.commands(code).find(tok).command if requests[i].target is routing.Target.CLOSE else None
                steps.append(Step(
                    i, "control", BRAIN if closed else WAIT, None, said, control=requests[i],
                    recipe=self._command_lines(closing, bool(site or browser), last) if closing else ()))
                continue
            remembered = ""
            follow, is_unplaced, is_on_player = 0, False, playback.is_play_site(site, _SITES)
            domain = _DOMAIN.search(after) if intent in ("open", "want") else None
            extra = self._clean(p, tok[vlen:]) if domain else []
            if domain and len(extra) > domain.group(1).count(".") + 1:
                domain = None             # "open example.com in a new tab": more is asked than going there
            how = searchgrammar.sort_how(p, tok) if closed and intent not in ("search", "play") and not domain else ""
            ordered = site_sort_url(self._results_page(steps, site), how) if how else None
            people = (self._people_step(p, tok, raw, vlen, after, site, closed, intent)
                      if intent in ("open", "want", "search", "none") else None)
            if people is not None:            # one address, so "y abrí el primero" works on what it leaves
                status, line = people
            elif ordered:
                # "show me the cheapest" where the way of ordering is known: the same results, by address
                status, line = READY, f'open_url "{ordered}"'
            elif domain and domain.group(1).lower().rsplit(".", 1)[-1] in _TLDS:
                # "abrí example.com": an address needs no catalogue (and none of its words is a name to look up)
                status, line = (READY, f'open_url "https://{domain.group(1).lower()}"') if (closed or soft) else (WAIT, None)
            elif intent in ("open", "want") and self._nth(p, tok[vlen:]):
                # "abrí el primer video" is the first of what the page shows, not a site with a
                # name that sounds like it ("prime video" is one letter away from "primer video").
                status, line = (BRAIN if closed else WAIT), None
            elif intent in ("open", "want"):
                status, line = self._target(p, tok[vlen:], closed or soft)
                remembered = self._memory_hit or ""           # parsing counts nothing: the caller does, once it ran
                if not closed and (status == BRAIN or not (soft or p.show_words.isdisjoint(tok[:vlen]))):
                    status, line = WAIT, None                 # a soft close never gives up on a clause
            elif intent == "search":
                keep_articles = any(playback.is_play_site(place, _SITES) for place in (leading_site, site))
                query_words = playback.without_web(p, after.split())
                q, video = playback.query(
                    p, quoted.strip_quotation_marks(query_words), keep_articles, literal=bool(quoted.find_spans(after)))
                destination = leading_site or (config().get("play_site") if video else site)
                here = site_search_url(destination, q, code) if q else None
                known = (playback.named_site_search(context, after) or here) if q else None      # a named site wins
                web = config()["search_url"].format(q=urllib.parse.quote_plus(q))
                asked = playback.named_site(context, after) or leading_site or (site if opened else None)
                is_web_asked = query_words != after.split() or not p.own_things.web_verbs.isdisjoint(tok[:vlen])
                is_unasked = not is_web_asked and playback.is_unasked_web_search(known or web, web, asked)
                is_own = is_unasked and p.own_things.are_searched(tok, vlen)
                is_web_search = not here or (here == web and not opened and not leading_site)
                if not (closed and q):
                    status, line = (BRAIN if closed else WAIT), None
                elif is_own or (is_web_search and ownsearch.is_own_search(p, _SITES, after)):
                    status, line = BRAIN, None                # the web does not have what only the user has
                elif not (known or is_web_asked or browser) and (opened or site):
                    status, line = BRAIN, None                # something is open but we do not know how it searches
                else:                                         # a web search when no site is open, or only a browser
                    status, line = READY, f'open_url "{known or web}"'
                    is_unplaced = is_unasked and not (asked or opened or site)
            elif intent == "play":
                after_tokens, after_quoted = playback.site_tokens(after)
                named_url, words = playback.split_named_site(context, after_tokens, after_quoted)
                if not (named_url or leading_site) and visible.relative(p, tok[vlen:]):
                    steps.append(Step(i, "control", BRAIN if closed else WAIT, None, said, control=visible.media(
                        is_described=len(tok) > vlen + visible.LONGEST_BARE_SUBJECT)))
                    continue
                q = playback.play_query(p, words)
                rest = [t for t in tok[vlen:] if t not in p.articles]
                there = None
                if q and (named_url or leading_site):
                    there = site_search_url(named_url or leading_site, q, code)
                elif q and (site or not opened):
                    there = site_search_url(site, q, code) or site_search_url(config().get("play_site"), q, code)
                is_told = tok[-1] in p.result_words and tok[vlen:vlen + 1] and tok[vlen] in p.definite_articles
                if not q or is_told or p.described_media.width_at(tok, vlen) or (      # "the shorter one"
                        rest and (rest[0] in p.ordinals or rest[0] in p.play_controls)):
                    # "play", "play the first one", "play the next song": the player on screen decides
                    status, line = (BRAIN if closed else WAIT), None
                elif not closed:
                    status, line = WAIT, None
                elif tuple(rest) in p.play_generic and not named_url and not leading_site and not site:
                    path = self._apps_index().get(" ".join(rest))
                    status, line = (READY, _app_line(path)) if path else (BRAIN, None)
                elif not (named_url or leading_site or playback.is_play_site(site, _SITES) or after_quoted
                          or playback.media_request(context, tok[vlen:]) or vlen > 1):
                    status, line = BRAIN, None
                elif there:
                    status, line, follow = READY, f'open_url "{there}"', 1
                else:
                    status, line = BRAIN, None
            elif intent == "scroll":
                status, line = self._scroll_step(p, tok[vlen:], closed, grown)
            elif intent == "window":
                status, line = self._window_step(p, tok[vlen:], closed)
            elif intent == "player":
                control, more = clausewords.player(p, tok[vlen:])
                if control and player_key(site, control) and (closed or not more):
                    status, line = READY, _player_line(control)
                else:
                    status, line = (BRAIN if closed else WAIT), None
            else:
                status, line = (BRAIN if closed else WAIT), None
            ordinal = 0
            is_whole = intent == "other" and self.commands(code).find(tok[:vlen]).command    # "take a screenshot ..."
            if status != READY and not is_whole and intent in ("open", "want", "other", "play"):
                ordinal = self._nth(p, tok[vlen:])                 # the screen decides which element that is
                if ordinal:
                    status = BRAIN if closed else WAIT
            if status == READY and line and intent not in ("scroll", "window", "player"):
                # a scroll, a window moved or a player key leaves the page in front as it was
                opened = True
                m = re.match(r'open_url "(.*)"$', line)
                if m:
                    site = m.group(1)                         # later clauses act inside this site
                    browser = False
                elif line.startswith("open_app"):
                    site = None
                    browser = _opened_browser(line, self.browser_path())
                elif line.startswith("open_path"):
                    site = None
                    browser = False
            elif status == BRAIN:
                opened = True
            is_media = follow > 0 and p.game_words.isdisjoint(tok) and (
                is_on_player or playback.media_request(context, tok[vlen:]))
            step_intent = "none" if intent == "want" and status != READY else ("open" if intent == "want" else intent)
            steps.append(Step(i, step_intent, status, line, said, ordinal, remembered if status == READY else "",
                              follow if status == READY else 0, is_unplaced=is_unplaced, is_media=is_media))
        return steps
