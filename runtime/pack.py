from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from . import lang as L
from . import routing
from .barescroll import DIRECTIONS, BareScroll, verb_phrases
from .ownplaces import read_own_places
from .ownthings import OwnThings
from .phrases import PhraseIndex
from .playback import TOKEN as _TOKEN, starts as _starts
from .scrollgrammar import ScrollGrammar
from .spokenpattern import every_wording
from .verbindex import VerbIndex

_SCROLL: dict | None = None


@dataclass(frozen=True)
class PackSource:
    data: dict
    scroll: dict
    controls: routing.Phrases
    expand_folder: Callable[[str], str]


def scroll_phrases(read: Callable[[], dict]) -> dict:
    """data/scroll.yaml (direction -> the phrases people say), read once."""
    global _SCROLL
    if _SCROLL is None:
        _SCROLL = read() or {}
    return _SCROLL


def _phrases(items) -> PhraseIndex:
    out = {tuple(L.fold(str(p)).split()) for p in items or []}
    return PhraseIndex(sorted((p for p in out if p), key=len, reverse=True))


def _content(toks: list[str], fillers, articles) -> tuple:
    """The words of a clause that carry its meaning: fillers and articles dropped, so that
    "che, bajá un poco" and "bajá un poco" are the same request."""
    out: list[str] = []
    i = 0
    while i < len(toks):
        n = _starts(toks, i, fillers)
        if n:
            i += n
        elif toks[i] in articles:
            i += 1
        else:
            out.append(toks[i])
            i += 1
    return tuple(out)


def _control_words(p: _Pack, toks: list[str]) -> tuple:
    """Drop fillers and articles except a press verb that starts with a filler ("dale al")."""
    phrase = p.controls.press_prefix(tuple(toks))
    if not phrase:
        return _content(toks, p.fillers, p.articles)

    return phrase + _content(toks[len(phrase):], p.fillers, p.articles)


def _strip_phrases(tokens: list[str], phrases) -> list[str]:
    """The tokens left after every occurrence of the phrases is gone, longest first."""
    out: list[str] = []
    i = 0
    while i < len(tokens):
        n = _starts(tokens, i, phrases)
        if n:
            i += n
        else:
            out.append(tokens[i])
            i += 1
    return out


def application_after_filler(pack: _Pack, tokens: list[str], installed: dict[str, str]) -> str | None:
    """Resolve a polite opening only if the remaining words name an installed app."""
    position = _starts(tokens, 0, pack.fillers)
    if not position:
        return None

    while position < len(tokens) and tokens[position] in pack.articles:
        position += 1
    return installed.get(" ".join(tokens[position:]))


def without_app_words(pack: _Pack, tokens: list[str], installed: dict[str, str]) -> list[str]:
    """The words of a target without the generic nouns ("app", "page") that are not part of an installed app's name."""
    generic = {position for position, token in enumerate(tokens) if token in pack.app_words}
    if not generic:
        return tokens

    for width in range(len(tokens), 1, -1):
        for start in range(len(tokens) - width + 1):
            named = set(range(start, start + width))
            if generic & named and " ".join(tokens[start:start + width]) in installed:
                generic -= named

    return [token for position, token in enumerate(tokens) if position not in generic]


def _scroll_index(directions, fillers, articles) -> list[tuple[tuple, str]]:
    """[(words, direction)] for one language, longest first. Both sides of the match drop
    fillers and articles, because an article sits inside many of the phrases."""
    out: dict[tuple, str] = {}
    for direction, phrases in (directions or {}).items():
        for phrase in phrases or []:
            words = _content(_TOKEN.findall(L.fold(str(phrase))), fillers, articles)
            if words:
                out.setdefault(words, str(direction))     # two spellings of one phrase are one
    return sorted(out.items(), key=lambda item: len(item[0]), reverse=True)


def _content_phrases(items, fillers, articles) -> list[tuple]:
    """Phrases folded with fillers and articles dropped, longest first."""
    out = {_content(L.fold(str(item)).split(), fillers, articles) for item in items or []}
    return sorted((phrase for phrase in out if phrase), key=len, reverse=True)


def _window_index(window_words, fillers, articles) -> list[tuple[tuple, str]]:
    """[(words, side)] for one language, longest first: the phrases that put the front window on
    a side of its screen, with fillers and articles dropped on both sides of the match."""
    out: dict[tuple, str] = {}
    for side, phrases in (window_words or {}).items():
        for phrase in phrases or []:
            words = _content(_TOKEN.findall(L.fold(str(phrase))), fillers, articles)
            if words:
                out.setdefault(words, str(side))
    return sorted(out.items(), key=lambda item: len(item[0]), reverse=True)


def _control_index(control_words, fillers, articles) -> list[tuple[tuple, str]]:
    """[(words, control)] for one language, longest first: the phrases that ask a video page for
    one of its controls, with fillers and articles dropped on both sides of the match."""
    out: dict[tuple, str] = {}
    for control, phrases in (control_words or {}).items():
        for phrase in phrases or []:
            words = _content(_TOKEN.findall(L.fold(str(phrase))), fillers, articles)
            if words:
                out.setdefault(words, str(control))
    return sorted(out.items(), key=lambda item: len(item[0]), reverse=True)


def _player_line(control: str) -> str:
    """The action line that asks for a player control. Play and pause is the Mac's own media
    line, which the executor already sends to the page when a video page is in front; the rest
    name the control for the executor to look up in the page's own keys."""
    return "key playpause" if control == "play" else f"key player.{control}"


class _Pack:
    def __init__(self, code: str, source: PackSource) -> None:
        f = source.data or {}
        self.code = code
        self.conj = _phrases(f.get("conjunctions"))
        self.fillers = _phrases(f.get("fillers"))
        self.references = {L.fold(str(word)) for word in (f.get("deixis") or {}).get("words", [])}
        self.articles = {L.fold(str(a)) for a in f.get("articles") or []}
        self.verbs = [(p, intent) for intent, vs in (f.get("verbs") or {}).items() for p in _phrases(vs)]
        clitics = f.get("search_clitics", {})
        indirect = [(phrase[:-1] + (L.fold(word), phrase[-1]), intent) for phrase, intent in self.verbs
                    if intent == "search" and len(phrase) > 1 for word in clitics.get(phrase[-2], [])]
        self.verbs.extend(indirect)
        self.topic_modifiers = {L.fold(word) for word in f.get("topic_modifiers", [])}
        self.search_references = {L.fold(word) for word in f.get("search_references", [])}
        self.reference_joins = {L.fold(word) for word in f.get("reference_joins", [])}
        self.about_words = _phrases(f.get("about_words"))
        self.subject_openings = _phrases(f.get("subject_openings"))
        self.media_verbs = _phrases(f.get("media_verbs"))
        known_verbs = {phrase for phrase, _ in self.verbs}
        self.search_breaks = _phrases(f.get("search_breaks"))
        self.verbs.extend((phrase, "other") for phrase in {*self.media_verbs, *self.search_breaks} - known_verbs)
        self.verbs.sort(key=lambda x: len(x[0]), reverse=True)
        self.verb_index = VerbIndex(self.verbs)
        self.switch_verbs = _phrases(said for entry in f.get("switch_verbs") or [] for said in every_wording(entry))
        self.described_media = _phrases(f.get("described_media"))
        self.quit_verbs = _phrases(f.get("quit_verbs"))
        self.folder_words = {L.fold(str(w)) for w in f.get("folder_words") or []}
        self.show_words = {L.fold(str(w)) for w in f.get("show_words") or []}
        self.app_words = {L.fold(str(w)) for w in f.get("app_words") or []}
        self.page_words = _phrases(f.get("page_words"))
        self.target_noise = _phrases(f.get("target_noise"))
        self.trailing_noise = _phrases(f.get("trailing_noise"))
        self.open_actions = _phrases(f.get("open_actions"))
        self.open_prefixes = _phrases(f.get("open_prefixes"))
        self.want_words = _phrases(f.get("want_words"))
        self.open_states = {L.fold(str(w)) for w in f.get("open_state_words") or []}
        self.video_prefixes = _phrases(f.get("video_prefixes"))
        self.media_words = {L.fold(str(w)) for w in f.get("media_words") or []}
        self.game_words = {L.fold(str(word)) for word in f.get("game_words") or []}
        self.media_suffixes = _phrases(f.get("media_suffixes"))
        self.search_suffixes = _phrases(f.get("search_suffixes"))
        self.search_articles = {L.fold(word) for word in f.get("search_articles", [])}
        self.definite_articles = {L.fold(word) for word in f.get("definite_articles", [])}
        self.indefinite_articles = {L.fold(word) for word in f.get("indefinite_articles", [])}
        self.search_prefixes = _phrases(f.get("search_prefixes"))
        self.contractions = {L.fold(str(key)): tuple(token for part in value for token in L.fold(str(part)).split())
                             for key, value in (f.get("contractions") or {}).items()}
        search_particles = f.get("search_particles") or []
        before_particles = f.get("search_before_particles") or []
        self.search_particles = {L.fold(str(w)) for w in [*search_particles, *before_particles]}
        self.place_particles = {L.fold(str(w)) for w in before_particles}
        self.own_places = read_own_places(f.get("own_places"))
        self.site_before_joins = _phrases([*search_particles, *before_particles])
        self.site_joins = _phrases([*search_particles, *(f.get("search_connectors") or [])])
        self.site_before_words = {phrase[0] for phrase in self.site_before_joins if len(phrase) == 1}
        self.search_join = min((L.fold(str(word)) for word in search_particles if " " not in str(word)),
                               key=len, default="")
        self.search_sections = {L.fold(str(w)) for w in f.get("search_sections") or []}
        self.search_instruction_patterns = _phrases(f.get("search_instruction_patterns"))
        self.search_nouns = {L.fold(str(w)) for w in f.get("search_nouns") or []}
        self.search_noun_verbs = _phrases(f.get("search_noun_verbs"))
        self.search_noun_prefixes = _phrases(f.get("search_noun_prefixes"))
        self.spoken_dots = {L.fold(str(w)) for w in f.get("spoken_dots") or []}
        self.folders = {L.fold(str(k)): source.expand_folder(str(v)) for k, v in (f.get("folders") or {}).items()}
        self.aliases = {L.fold(str(k)): str(v) for k, v in (f.get("aliases") or {}).items()}
        self.ordinals = {L.fold(str(k)): int(v) for k, v in (f.get("ordinals") or {}).items()}
        self.newest_first = {L.fold(str(w)) for w in f.get("newest_first") or []}
        self.result_words = {L.fold(str(w)) for w in f.get("result_words") or []}
        self.play_controls = {L.fold(str(w)) for w in f.get("play_controls") or []}
        self.play_generic = set(_phrases(f.get("play_generic")))
        # "the web" said as the place to search is not part of what is searched for
        self.web_place = sorted(
            (tuple(L.fold(str(x)).split()) for x in f.get("web_place") or []), key=len, reverse=True)
        own_things = f.get("own_things") or {}
        self.own_things = OwnThings(
            owners=frozenset(L.fold(str(word)) for word in own_things.get("owners") or []),
            things=_phrases(own_things.get("things")),
            joins=_phrases([*(own_things.get("joins") or []), *(f.get("fillers") or [])]),
            openings=_phrases(own_things.get("openings")),
            web_verbs=frozenset(L.fold(str(word)) for word in own_things.get("web_verbs") or []),
        )
        self.sort_words = {how: _content_phrases(words, self.fillers, self.articles)
                           for how, words in (f.get("sort_words") or {}).items()}
        self.sort_frames = _content_phrases(f.get("sort_frames"), self.fillers, self.articles)
        self.task_openings = _phrases(f.get("task_openings"))
        self.task_markers = _phrases(f.get("task_markers"))
        self.account_words = _phrases(f.get("account_words"))
        self.remember_words = {L.fold(str(w)) for w in f.get("remember_words") or []}
        self.repeat = _phrases(f.get("repeat_words"))
        self.until = _phrases(f.get("until_words"))
        patterns = f.get("scroll_patterns") or {}
        said_verbs = verb_phrases(patterns)
        scroll_verbs = [
            (phrase, None if direction == "neutral" else direction)
            for direction in DIRECTIONS
            for phrase in _content_phrases(said_verbs.get(direction), self.fillers, self.articles)]
        scroll_verbs.sort(key=lambda item: len(item[0]), reverse=True)
        targets = tuple(_content_phrases(patterns.get("targets"), self.fillers, self.articles))
        amounts = tuple(_content_phrases(patterns.get("amounts"), self.fillers, self.articles))
        ways = f.get("scroll_ways") or {}
        scroll_directions = sorted(
            ((phrase, direction) for direction in ways
             for phrase in _content_phrases(ways[direction], self.fillers, self.articles)),
            key=lambda item: len(item[0]), reverse=True)
        self.scroll_grammar = ScrollGrammar(
            prefixes=tuple(_content_phrases(patterns.get("prefixes"), self.fillers, self.articles)),
            verbs=tuple(scroll_verbs),
            targets=targets,
            amounts=amounts,
            directions=tuple(scroll_directions),
        )
        self.bare_scroll = BareScroll(
            prefixes=self.scroll_grammar.prefixes,
            verbs=tuple(phrase for phrase, direction in scroll_verbs if direction is None),
            targets=targets,
            amounts=amounts,
        )
        self.point = {shape: _phrases(phrases) for shape, phrases in (f.get("point_words") or {}).items()}
        self.math = f.get("math") or {}
        self.math_lead_in = _phrases(self.math.get("lead_in"))
        self.math_articles = {L.fold(str(w)) for w in self.math.get("articles") or []}
        # Tasks that are always done the same way ("write a note that says ...", "record a voice
        # memo"): [(the words before the free text, whether free text follows, the action lines)].
        self.recipes = []
        for r in f.get("recipes") or []:
            for phrase in (said for written in r.get("say") or [] for said in every_wording(str(written))):
                before, free, after = phrase.partition("{text}")
                words = tuple(L.fold(w) for w in _TOKEN.findall(before))
                tail = tuple(L.fold(w) for w in _TOKEN.findall(after))      # "go back to the {text} page"
                self.recipes.append((words, bool(free), tuple(str(x) for x in r.get("do") or []), tail))
        self.jot_words = _phrases(f.get("jot_words"))
        self.recipes.sort(key=lambda x: len(x[0]) + len(x[3]), reverse=True)
        self.scroll = _scroll_index((source.scroll.get(code) if source.scroll else None), self.fillers, self.articles)
        self.window = _window_index(f.get("window_words"), self.fillers, self.articles)
        self.player = _control_index(f.get("player_words"), self.fillers, self.articles)
        self.controls = source.controls
        self.player.extend(_control_index({"fullscreen": self.controls.fullscreen}, self.fillers, self.articles))
        self.people_words = {L.fold(str(w)) for w in f.get("people_words") or []}
        self.people_particles = {L.fold(str(w)) for w in f.get("people_particles") or []}
        self.people_at_words = {L.fold(str(w)) for w in f.get("people_at_words") or []}

    def starts_task(self, tokens: list[str]) -> bool:
        """Recognize a task phrase at the start of an unquoted clause."""
        return bool(self.task_openings.width_at(tokens, 0) or self.task_markers.width_at(tokens, 0))
