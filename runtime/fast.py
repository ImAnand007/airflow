"""The fast path: act on a partial transcript without any model.

    steps = Router().parse("abrí Safari y andá a Wiki", "es")
    # [Step(0, "open", READY, 'open_app "Safari"'), Step(1, "open", WAIT, None)]

A transcript is split into clauses at the pack's conjunctions. A clause that starts with an
`open` verb and names something from a closed set (an installed app, a known folder, a known
site, the default browser) is READY the moment the name is complete and unambiguous, even
while the user is still speaking. So is a `scroll` clause whose words say how to move the page
(data/scroll.yaml). A `search` clause is READY when it is closed (its text is free).
Everything else is BRAIN: left to a selector or planner once the clause is closed.

A clause is closed when another clause follows it, when the utterance is final, or (for
names that are already resolved) after a short silence.

All words come from the language pack's `fast` section; nothing here is language-specific.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from dataclasses import dataclass

import yaml

from . import apps
from . import environment
from . import hosts
from . import lang as L
from . import playback
from . import quoted
from . import routing
from .playback import TOKEN as _TOKEN, bare as _bare, ends as _ends, starts as _starts
from .scrollgrammar import ScrollGrammar
from .progress.goals import parse_goal
from .until import repeatable_line, without_until

READY, WAIT, BRAIN = "ready", "wait", "brain"
_DOMAIN = re.compile(r"(?<![\w@.])((?:[a-z0-9-]+\.)+[a-z]{2,})(?![\w.]*@)\b", re.I)
_TLDS = {"com", "org", "net", "ar", "io", "dev", "app", "edu", "gob", "gov", "es", "co", "ai", "tv", "me", "info", "uk", "mx", "br", "cl", "uy", "us", "de", "fr", "it"}
# A name said with a possessive ("Ada Lovelace's profile") carries the marker, not the name.
_POSSESSIVE = re.compile(r"['’]s$", re.I)
# A handle names an account on a site: letters, digits, dot, dash, underscore, nothing else.
_HANDLE = re.compile(r"^[A-Za-z0-9._-]+$")
_AT_HANDLE = re.compile(r"(?<!\w)@([A-Za-z0-9._-]+)")
_CFG: dict | None = None
_SCROLL: dict | None = None


def config() -> dict:
    global _CFG
    if _CFG is None:
        with open(os.path.join(L.ROOT, "data", "fast.yaml"), encoding="utf-8") as f:
            _CFG = yaml.safe_load(f) or {}
        _CFG["sites"] = {L.fold(str(k)): str(v) for k, v in (_CFG.get("sites") or {}).items()}
        # host -> (results URL with {q}, how {q} is encoded)
        _CFG["site_search"] = {str(k).lower(): (str(v), "dashes" if "listado." in str(v) else "plus")
                               for k, v in (_CFG.get("site_search") or {}).items()}
        _CFG["private_hosts"] = {hosts.match_key(str(h)) for h in (_CFG.get("private_host_suffixes") or [])}
        _CFG["private_bundles"] = {str(b).lower() for b in (_CFG.get("private_bundles") or [])}
        _load_catalogue(_CFG)
        _CFG["browser_apps"] = {L.fold(str(n)) for n in (_CFG.get("browser_apps") or [])}
        # The host of every known site, so a dictated domain ("youtube punto com") finds its URL.
        site_hosts: dict[str, str] = {}
        for url in _CFG["sites"].values():
            host = _url_host(url)
            if not host:
                continue
            for name in (host, hosts.match_key(host)):
                site_hosts.setdefault(name, url)
        _CFG["host_sites"] = site_hosts

        roots: dict[str, list[tuple[tuple[str, ...], str, int]]] = {}
        rank = 0
        for name, url in _CFG["sites"].items():
            if not _is_search_root(url):
                continue
            parts = tuple(name.split())
            if not parts:
                continue
            roots.setdefault(parts[0], []).append((parts, url, rank))
            rank += 1

        _CFG["search_roots"] = roots
    return _CFG


def scroll_phrases() -> dict:
    """data/scroll.yaml (direction -> the phrases people say), read once."""
    global _SCROLL
    if _SCROLL is None:
        with open(os.path.join(L.ROOT, "data", "scroll.yaml"), encoding="utf-8") as f:
            _SCROLL = yaml.safe_load(f) or {}
    return _SCROLL


def _load_catalogue(cfg: dict) -> None:
    """data/sites.yaml: a few hundred sites by the names people say, each with its home page and,
    where it was checked, its search-results URL. What data/fast.yaml already names keeps its
    own entry."""
    path = os.path.join(L.ROOT, "data", "sites.yaml")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        entries = yaml.safe_load(f) or []
    for e in entries:
        url = str(e.get("url") or "")
        if not url.startswith("https://"):
            continue
        host = hosts.match_key(hosts.canonical_url_host(url))
        if e.get("private"):
            cfg["private_hosts"].add(host)
        for names in (e.get("names") or {}).values():
            for name in names or []:
                cfg["sites"].setdefault(L.fold(str(name)), url)
        if e.get("search"):
            cfg["site_search"].setdefault(host, (str(e["search"]), str(e.get("search_style") or "plus")))
        if e.get("result_path"):
            cfg.setdefault("site_result_path", {})[host] = str(e["result_path"])
        if isinstance(e.get("player_states"), dict):
            cfg.setdefault("site_player_states", {})[host] = {str(k): [str(x) for x in v] for k, v in e["player_states"].items()}
        if e.get("result_links"):
            cfg.setdefault("site_result_links", {})[host] = str(e["result_links"])
        if e.get("result_skip"):
            cfg.setdefault("site_result_skip", {})[host] = [str(x) for x in e["result_skip"]]
        if isinstance(e.get("player_keys"), dict):
            cfg.setdefault("site_player_keys", {})[host] = {str(k): str(v) for k, v in e["player_keys"].items()}
        style = str(e.get("search_style") or "plus")
        for field in ("people", "handle"):
            if e.get(field):
                cfg.setdefault("site_" + field, {})[host] = (str(e[field]), style)
        if isinstance(e.get("sort"), dict):
            cfg.setdefault("site_sort", {})[host] = e["sort"]


def _url_host(url: str | None) -> str:
    """The canonical host of a web address, or "" when it is missing or malformed."""
    if not url:
        return ""
    try:
        return hosts.canonical_url_host(url)
    except ValueError:
        return ""


def is_private(url: str | None, bundle_id: str | None) -> bool:
    """Whether what is in front belongs to the person (a bank, a government site, mail, messages,
    a terminal): its content stays on the Mac even when the cloud model is allowed."""
    cfg = config()
    if (bundle_id or "").lower() in cfg["private_bundles"]:
        return True
    return hosts.is_private_url(url, cfg["private_hosts"])


def _encoded(query: str, style: str) -> str:
    """A query the way a site's address carries it (data/sites.yaml: search_style)."""
    if style == "dashes":
        return urllib.parse.quote(query.replace(" ", "-"))
    if style == "percent":
        return urllib.parse.quote(query)
    return urllib.parse.quote_plus(query)


def _is_private_search_url(url: str | None) -> bool:
    """Whether this address is one whose searches must stay off the web."""
    if not url:
        return False
    from . import privacy
    return privacy.is_private(url, None)


def site_search_url(url: str | None, query: str) -> str | None:
    """The search-results URL of the site that `url` belongs to, when we know how it searches."""
    if not url or _is_private_search_url(url):
        return None
    host = _url_host(url)
    if not host:
        return None
    for domain, (template, style) in config()["site_search"].items():
        if hosts.matches_host(host, (domain,)):
            return template.format(q=_encoded(query, style))
    return None


def _is_search_root(url: str | None) -> bool:
    """Whether this root site has its own search results page."""
    if not url or is_private(url, None):
        return False
    if urllib.parse.urlparse(url).path not in ("", "/"):
        return False
    host = _url_host(url)
    if not host:
        return False
    return any(hosts.matches_host(host, (domain,)) for domain in config()["site_search"])


def _site_address(url: str | None, what: str) -> tuple[str, str] | None:
    """(address with {q}, encoding style) of one of a site's addresses (data/sites.yaml), or None."""
    if not url:
        return None
    host = _url_host(url)
    if not host:
        return None
    for domain, value in (config().get("site_" + what) or {}).items():
        if hosts.matches_host(host, (domain,)):
            return value
    return None


def site_people_url(url: str | None, query: str) -> str | None:
    """The address of a site's search for people, accounts or channels (data/sites.yaml: people),
    or None where the site has none."""
    found = _site_address(url, "people")
    return found[0].format(q=_encoded(query, found[1])) if found and query else None


def site_handle_url(url: str | None, handle: str) -> str | None:
    """The address of an account by its handle (data/sites.yaml: handle), or None."""
    found = _site_address(url, "handle")
    return found[0].format(q=_encoded(handle, found[1])) if found and handle else None


# The controls that share their key with another: a switch has one key and two states.
PLAYER_SAME_KEY = {"pause": "play", "resume": "play", "unmute": "mute", "windowed": "fullscreen"}


def player_key(url: str | None, control: str) -> str:
    """The page's own key for a player control on the site `url` belongs to (data/sites.yaml:
    player_keys), or "" when the site or the control is not known."""
    control = PLAYER_SAME_KEY.get(control, control)
    if not url or not control:
        return ""
    host = _url_host(url)
    if not host:
        return ""
    for domain, keys in (config().get("site_player_keys") or {}).items():
        if hosts.matches_host(host, (domain,)):
            return str(keys.get(control) or "")
    return ""


def site_fact(url: str | None, what: str) -> str:
    """One thing data/sites.yaml knows about the site an address belongs to ("result_path": what
    a result's address looks like there), or ""."""
    if not url:
        return ""
    host = _url_host(url)
    if not host:
        return ""
    for domain, value in (config().get("site_" + what) or {}).items():
        if hosts.matches_host(host, (domain,)):
            return value
    return ""


def site_sort_url(url: str | None, how: str) -> str | None:
    """The same page of results, in another order ("low": cheapest first, "high": dearest first),
    for the sites whose way of ordering is known (data/sites.yaml: sort). None for any other page:
    there the order is chosen on the screen, by whoever can see it."""
    if not url:
        return None
    host = _url_host(url)
    if not host:
        return None
    parts = urllib.parse.urlparse(url)
    for domain, ways in (config().get("site_sort") or {}).items():
        if not hosts.matches_host(host, (domain,)):
            continue
        way = ways.get(how) if isinstance(ways, dict) else None
        if not isinstance(way, dict):
            return None
        if way.get("append"):                      # the order is the end of the path (Mercado Libre)
            path = re.sub(r"_OrderId_[^/?#]*", "", parts.path).rstrip("/")
            if not path:
                return None
            return urllib.parse.urlunparse(parts._replace(path=path + str(way["append"]), query="", fragment=""))
        if way.get("param"):                       # the order is a parameter of the search
            key, _, value = str(way["param"]).partition("=")
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != key]
            if not query:
                return None                        # not a page of results
            return urllib.parse.urlunparse(parts._replace(query=urllib.parse.urlencode(query + [(key, value)]), fragment=""))
    return None


class _Sites:
    def sites(self) -> dict[str, str]:
        """The known sites by the names people say."""
        return config()["sites"]

    def is_search_root(self, url: str) -> bool:
        """Whether this root site has its own search results page."""
        return _is_search_root(url)

    def is_private(self, url: str) -> bool:
        """Whether this site belongs to the person and must stay local."""
        return _is_private_search_url(url)

    def search_url(self, url: str | None, query: str) -> str | None:
        """The search-results URL of the site that `url` belongs to."""
        return site_search_url(url, query)

    def play_site(self) -> str | None:
        """The configured site where playback searches happen."""
        value = config().get("play_site")
        return str(value) if value else None


_SITES = _Sites()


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
    is_private: bool = False  # a search or play target kept off the web: never sent to the cloud planner


def _phrases(items) -> list[tuple]:
    out = {tuple(L.fold(str(p)).split()) for p in items or []}
    return sorted((p for p in out if p), key=len, reverse=True)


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


def _scroll_index(code: str, fillers, articles) -> list[tuple[tuple, str]]:
    """[(words, direction)] for one language, longest first. Both sides of the match drop
    fillers and articles, because an article sits inside many of the phrases."""
    out: dict[tuple, str] = {}
    for direction, phrases in (scroll_phrases().get(code) or {}).items():
        for phrase in phrases or []:
            words = _content(L.fold(str(phrase)).split(), fillers, articles)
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
            words = _content(L.fold(str(phrase)).split(), fillers, articles)
            if words:
                out.setdefault(words, str(side))
    return sorted(out.items(), key=lambda item: len(item[0]), reverse=True)


def _control_index(control_words, fillers, articles) -> list[tuple[tuple, str]]:
    """[(words, control)] for one language, longest first: the phrases that ask a video page for
    one of its controls, with fillers and articles dropped on both sides of the match."""
    out: dict[tuple, str] = {}
    for control, phrases in (control_words or {}).items():
        for phrase in phrases or []:
            words = _content(L.fold(str(phrase)).split(), fillers, articles)
            if words:
                out.setdefault(words, str(control))
    return sorted(out.items(), key=lambda item: len(item[0]), reverse=True)


def _player_line(control: str) -> str:
    """The action line that asks for a player control. Play and pause is the Mac's own media
    line, which the executor already sends to the page when a video page is in front; the rest
    name the control for the executor to look up in the page's own keys."""
    return "key playpause" if control == "play" else f"key player.{control}"


class _Pack:
    def __init__(self, code: str):
        f = L.load(code).fast or {}
        self.code = code
        self.conj = _phrases(f.get("conjunctions"))
        self.fillers = _phrases(f.get("fillers"))
        self.articles = {L.fold(str(a)) for a in f.get("articles") or []}
        self.verbs = [(p, intent) for intent, vs in (f.get("verbs") or {}).items() for p in _phrases(vs)]
        self.media_verbs = _phrases(f.get("media_verbs"))
        known_verbs = {phrase for phrase, _ in self.verbs}
        self.verbs.extend((phrase, "other") for phrase in self.media_verbs if phrase not in known_verbs)
        self.verbs.sort(key=lambda x: len(x[0]), reverse=True)
        self.folder_words = {L.fold(str(w)) for w in f.get("folder_words") or []}
        self.app_words = {L.fold(str(w)) for w in f.get("app_words") or []}
        self.page_words = _phrases(f.get("page_words"))
        self.target_noise = _phrases(f.get("target_noise"))
        self.open_actions = _phrases(f.get("open_actions"))
        self.open_prefixes = _phrases(f.get("open_prefixes"))
        self.want_words = _phrases(f.get("want_words"))
        self.open_states = {L.fold(str(w)) for w in f.get("open_state_words") or []}
        self.video_prefixes = _phrases(f.get("video_prefixes"))
        self.media_words = {L.fold(str(w)) for w in f.get("media_words") or []}
        self.media_suffixes = _phrases(f.get("media_suffixes"))
        self.search_suffixes = _phrases(f.get("search_suffixes"))
        self.search_articles = {L.fold(word) for word in f.get("search_articles", [])}
        self.indefinite_articles = {L.fold(word) for word in f.get("indefinite_articles", [])}
        self.search_prefixes = _phrases(f.get("search_prefixes"))
        self.contractions = {L.fold(str(key)): tuple(token for part in value for token in L.fold(str(part)).split())
                             for key, value in (f.get("contractions") or {}).items()}
        self.search_particles = {L.fold(str(w)) for w in f.get("search_particles") or []}
        self.site_before_joins = _phrases(f.get("search_particles"))
        self.site_joins = _phrases([*(f.get("search_particles") or []), *(f.get("search_connectors") or [])])
        self.site_before_words = {phrase[0] for phrase in self.site_before_joins if len(phrase) == 1}
        self.search_join = min((word for word in self.search_particles if " " not in word), key=len, default="")
        self.search_sections = {L.fold(str(w)) for w in f.get("search_sections") or []}
        self.search_instruction_patterns = _phrases(f.get("search_instruction_patterns"))
        self.search_nouns = {L.fold(str(w)) for w in f.get("search_nouns") or []}
        self.search_noun_verbs = _phrases(f.get("search_noun_verbs"))
        self.search_noun_prefixes = _phrases(f.get("search_noun_prefixes"))
        self.spoken_dots = {L.fold(str(w)) for w in f.get("spoken_dots") or []}
        self.folders = {L.fold(str(k)): os.path.expanduser(str(v)) for k, v in (f.get("folders") or {}).items()}
        self.aliases = {L.fold(str(k)): str(v) for k, v in (f.get("aliases") or {}).items()}
        self.ordinals = {L.fold(str(k)): int(v) for k, v in (f.get("ordinals") or {}).items()}
        self.result_words = {L.fold(str(w)) for w in f.get("result_words") or []}
        self.play_controls = {L.fold(str(w)) for w in f.get("play_controls") or []}
        self.play_generic = set(_phrases(f.get("play_generic")))
        # "the web" said as the place to search is not part of what is searched for
        self.web_place = sorted((tuple(L.fold(str(x)).split()) for x in f.get("web_place") or []), key=len, reverse=True)
        self.sort_words = {how: _content_phrases(words, self.fillers, self.articles)
                           for how, words in (f.get("sort_words") or {}).items()}
        self.sort_frames = _content_phrases(f.get("sort_frames"), self.fillers, self.articles)
        self.task_markers = sorted(_phrases(f.get("task_markers")), key=len, reverse=True)
        self.account_words = _phrases(f.get("account_words"))
        self.remember_words = {L.fold(str(w)) for w in f.get("remember_words") or []}
        self.repeat = _phrases(f.get("repeat_words"))
        self.until = _phrases(f.get("until_words"))
        self.bare_scroll = set(_phrases(f.get("bare_scroll_words")))
        self.scroll_ways = {phrase: way for way, said in (f.get("scroll_ways") or {}).items() for phrase in _phrases(said)}
        patterns = f.get("scroll_patterns") or {}
        verbs = patterns.get("verbs") or {}
        scroll_verbs = [
            (phrase, None) for phrase in _content_phrases(verbs.get("neutral"), self.fillers, self.articles)
        ]
        for direction in ("down", "up"):
            scroll_verbs.extend(
                (phrase, direction) for phrase in _content_phrases(verbs.get(direction), self.fillers, self.articles))
        scroll_verbs.sort(key=lambda item: len(item[0]), reverse=True)
        ways = f.get("scroll_ways") or {}
        scroll_directions = sorted(
            ((phrase, direction) for direction in ways
             for phrase in _content_phrases(ways[direction], self.fillers, self.articles)),
            key=lambda item: len(item[0]), reverse=True)
        self.scroll_grammar = ScrollGrammar(
            prefixes=tuple(_content_phrases(patterns.get("prefixes"), self.fillers, self.articles)),
            verbs=tuple(scroll_verbs),
            targets=tuple(_content_phrases(patterns.get("targets"), self.fillers, self.articles)),
            amounts=tuple(_content_phrases(patterns.get("amounts"), self.fillers, self.articles)),
            directions=tuple(scroll_directions),
        )
        self.point = {shape: _phrases(phrases) for shape, phrases in (f.get("point_words") or {}).items()}
        self.math = f.get("math") or {}
        self.math_lead_in = _phrases(self.math.get("lead_in"))
        self.math_articles = {L.fold(str(w)) for w in self.math.get("articles") or []}
        # Tasks that are always done the same way ("write a note that says ...", "record a voice
        # memo"): [(the words before the free text, whether free text follows, the action lines)].
        self.recipes = []
        for r in f.get("recipes") or []:
            for phrase in r.get("say") or []:
                before, free, after = str(phrase).partition("{text}")
                words = tuple(L.fold(w) for w in _TOKEN.findall(before))
                tail = tuple(L.fold(w) for w in _TOKEN.findall(after))      # "go back to the {text} page"
                self.recipes.append((words, bool(free), tuple(str(x) for x in r.get("do") or []), tail))
        self.recipes.sort(key=lambda x: len(x[0]) + len(x[3]), reverse=True)
        self.scroll = _scroll_index(code, self.fillers, self.articles)
        self.window = _window_index(f.get("window_words"), self.fillers, self.articles)
        self.player = _control_index(f.get("player_words"), self.fillers, self.articles)
        self.controls = routing.phrases(code)
        self.player.extend(_control_index({"fullscreen": self.controls.fullscreen}, self.fillers, self.articles))
        self.people_words = {L.fold(str(w)) for w in f.get("people_words") or []}
        self.people_particles = {L.fold(str(w)) for w in f.get("people_particles") or []}
        self.people_at_words = {L.fold(str(w)) for w in f.get("people_at_words") or []}


def _near(word: str, verb: str) -> bool:
    """Whether `word` is `verb` with one letter missing, added or changed. Short words are left
    alone (with three letters almost anything is one letter away from something), and so is a
    first letter that is changed rather than added or missing: "danza" is not "lanza"."""
    if word == verb or len(word) < 3 or len(verb) < 4 or abs(len(word) - len(verb)) > 1:
        return False

    if len(word) == len(verb):
        at = [i for i, (x, y) in enumerate(zip(word, verb)) if x != y]
    else:
        short, long_ = (word, verb) if len(word) < len(verb) else (verb, word)
        at = [i for i in range(len(long_)) if long_[:i] + long_[i + 1:] == short][:1]

    if len(at) != 1:
        return False

    if at[0] == 0:
        return len(word) != len(verb) and max(len(word), len(verb)) >= 5

    return True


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
    """The default browser's bundle path (or the app named by FREEFALL_BROWSER, e.g. for a benchmark
    that must not open tabs in the browser the user works in)."""
    forced = environment.variable("BROWSER")
    if forced:
        hit = apps.resolve(forced)
        if hit is not None:
            return hit[0]
    try:
        from AppKit import NSWorkspace
        from Foundation import NSURL
        u = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_("https://example.com"))
        return str(u.path()) if u is not None else None
    except Exception:
        return None


def _app_line(path: str) -> str:
    return f'open_app "{os.path.basename(path)[:-4]}"'


def _opened_browser(line: str | None, browser: str | None) -> bool:
    """Whether an `open_app` line opened a browser, so a following search is a web search.

    The default browser is recognised by its path; the rest by the app names of
    `data/fast.yaml browser_apps`. Nothing here reads the disk, so tests stay on doubles.
    """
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
        # memory: an optional object with resolve(name, lang) -> line | None and
        # note_use(name, lang). Without it the router behaves exactly as before.
        self._memory = memory
        self._memory_hit: str | None = None
        # The installed apps of this Mac. A test gives its own, so no app is looked up on the disk.
        self.browser_path = default_browser
        self._apps_index = apps_index or apps.index
        self._apps_resolve = apps_resolve or apps.resolve
        self._is_folder = is_folder or os.path.isdir

    def pack(self, code: str) -> _Pack:
        if code not in self._packs:
            self._packs[code] = _Pack(code)
        return self._packs[code]

    @staticmethod
    def _site_in_range(folded: list[str], start: int, end: int) -> tuple[int, int, str] | None:
        """(start, length, url) for the longest searchable root site inside folded[start:end]."""
        best: tuple[int, int, str] | None = None
        best_rank = 0
        roots = config()["search_roots"]
        for i in range(start, end):
            for parts, url, rank in roots.get(folded[i], ()):
                size = len(parts)
                if i + size > end or tuple(folded[i:i + size]) != parts:
                    continue
                if best is None or size > best[1] or (size == best[1] and rank < best_rank):
                    best = (i, size, url)
                    best_rank = rank

        return best

    @staticmethod
    def _site_prefix_length(p: _Pack, folded: list[str]) -> int:
        """Length of an optional joining word plus a searchable root site at the start, or zero."""
        offset = 1 if folded and folded[0] in p.site_before_words else 0
        hit = Router._site_in_range(folded, offset, len(folded))
        if hit is None or hit[0] != offset:
            return 0

        return offset + hit[1]

    @staticmethod
    def _segment_intent(p: _Pack, tokens: list[str], start: int) -> str:
        """The verb intent a segment starts with, skipping fillers and a leading site mention."""
        i = start
        while i < len(tokens):
            n = _starts(tokens, i, p.fillers)
            if not n:
                break
            i += n
        if i >= len(tokens):
            return "none"
        site = Router._site_prefix_length(p, tokens[i:])
        for offset in ((i + site, i) if site else (i,)):
            intent, _ = Router._verb(p, tokens, offset)
            if intent != "none":
                return intent

        return "none"

    @staticmethod
    def _has_sort_evidence(p: _Pack, tokens: list[str], offset: int, width: int) -> bool:
        """Whether these words positively ask to order results according to the language pack."""
        clause_end = next(
            (index for index in range(offset + width, len(tokens)) if _starts(tokens, index, p.conj)),
            len(tokens),
        )
        if Router._sort_how(p, tokens[offset:clause_end]):
            return True

        return _starts(tokens, offset, p.task_markers) > width

    @staticmethod
    def _splits_search(p: _Pack, tokens: list[str], start: int) -> bool:
        """Whether a conjunction after a search starts a command instead of more query words."""
        i = start
        while i < len(tokens):
            n = _starts(tokens, i, p.fillers)
            if not n:
                break
            i += n
        if i >= len(tokens):
            return False
        site = Router._site_prefix_length(p, tokens[i:])
        for offset in ((i + site, i) if site else (i,)):
            intent, width = Router._verb(p, tokens, offset)
            if intent == "none":
                continue
            if intent in ("search", "open", "play", "scroll", "window", "player"):
                return True
            if Router._has_sort_evidence(p, tokens, offset, width):
                return True
            rest = [t for t in tokens[offset + width:offset + width + 3] if t not in p.articles]
            return bool(rest) and rest[0] in p.ordinals

        return False

    @staticmethod
    def _is_instruction_search(p: _Pack, tokens: list[str], start: int, end: int) -> bool:
        """Whether a search query carries a how-to question frame up to this position."""
        return any(_starts(tokens[:end], i, p.search_instruction_patterns) for i in range(start, end))

    @staticmethod
    def _keeps_search_conjunction(p: _Pack, tokens: list[str], start: int, position: int, width: int) -> bool:
        """Whether a conjunction belongs to a search query rather than starting a command."""
        is_query = (Router._segment_intent(p, tokens, start) == "search"
                    or Router._is_video_clause(p, tokens[start:position]))
        if not is_query:
            return False
        if Router._is_instruction_search(p, tokens, start, position):
            return True

        return not Router._splits_search(p, tokens, position + width)

    @staticmethod
    def _search_noun_joins(p: _Pack, tokens: list[str]) -> bool:
        """Whether these words only join a light verb to a site and its search noun."""
        allowed = p.articles | p.search_articles | p.indefinite_articles | p.search_particles
        allowed |= {word for phrase in p.site_joins for word in phrase}

        return all(token in allowed for token in tokens)

    @staticmethod
    def _search_noun(p: _Pack, tok: list[str], raw: list[str], start: int, end: int) -> tuple[int, str] | None:
        """(consumed length, site mention) for a positive polite prefix or direct light verb, a site
        and a search noun, or None."""
        verb_at = start
        while verb_at < end and (width := _starts(tok[verb_at:end], 0, p.search_noun_prefixes)):
            verb_at += width
        verb_length = _starts(tok[verb_at:end], 0, p.search_noun_verbs)
        if not verb_length:
            return None
        noun_at = next((i for i in range(verb_at + verb_length, min(end, verb_at + 8))
                        if tok[i] in p.search_nouns), None)
        if noun_at is None:
            return None
        site = Router._site_in_range(tok, verb_at + verb_length, noun_at)
        if site is None:
            return None
        site_start, site_size, _ = site
        between = tok[verb_at + verb_length:site_start] + tok[site_start + site_size:noun_at]
        if not Router._search_noun_joins(p, between):
            return None
        mention = " ".join(raw[site_start:site_start + site_size])
        site_text = f"{p.search_join} {mention}".strip()

        return noun_at + 1 - start, site_text

    @staticmethod
    def _open_request(p: _Pack, tok: list[str], start: int) -> tuple[int, str] | None:
        """(length, "open") when a polite prefix is followed by a core open action, else None."""
        at = start
        while (n := _starts(tok, at, p.open_prefixes)):
            at += n
        if at == start:
            return None
        width = _starts(tok, at, p.open_actions)
        if not width:
            return None
        return at + width - start, "open"

    @staticmethod
    def _wanted_open(p: _Pack, tok: list[str], start: int) -> tuple[int, str] | None:
        """(length, "want") when a want phrase asks for a target in an open state, else None."""
        width = _starts(tok, start, p.want_words)
        if not width:
            return None
        if not any(word in p.open_states for word in tok[start + width:]):
            return None
        return width, "want"

    @staticmethod
    def _starts_verb(p: _Pack, tokens: list[str], start: int, end: int) -> bool:
        """Whether a verb phrase begins at this position within the clause."""
        return any(
            start + len(phrase) <= end and tuple(tokens[start:start + len(phrase)]) == phrase
            for phrase, _ in p.verbs
        )

    @staticmethod
    def _verb(p: _Pack, tok: list[str], start: int) -> tuple[str, int]:
        """The intent and length of the verb phrase at this position, direct or composed."""
        direct = next(((len(phrase), name) for phrase, name in p.verbs
                       if tuple(tok[start:start + len(phrase)]) == phrase), None)
        candidates = [candidate for candidate in
                      (direct, Router._open_request(p, tok, start), Router._wanted_open(p, tok, start))
                      if candidate is not None]
        if not candidates:
            return "none", 0
        length, intent = max(candidates, key=lambda candidate: candidate[0])
        return intent, length

    # ---------------------------------------------------------------- clauses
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
        """Whether the clause carries a video frame, so a later conjunction stays in its subject."""
        return any(tuple(tokens[i:i + len(phrase)]) == phrase
                   for phrase in p.video_prefixes for i in range(len(tokens) - len(phrase) + 1))

    def clauses(self, text: str, code: str) -> list[tuple[str, int, list[str], list[str], str]]:
        """[(intent, verb length, folded tokens, raw tokens, text after the verb)] in spoken order."""
        p = self.pack(code)
        found = list(_TOKEN.finditer(text))
        raw = [m.group(0) for m in found]
        tok = [L.fold(t) for t in raw]
        quoted_ranges = quoted.find_spans(text)
        in_quotation = [quoted.is_inside(quoted_ranges, match.start(), match.end()) for match in found]
        # a token right after a pause the speech model wrote down (". " or ", ")
        after_pause = [i > 0 and bool(re.search(r"[.,;!?]", text[found[i - 1].end():found[i].start()])) for i in range(len(found))]
        verbs = [v for v, _ in p.verbs]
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
            if n and i + n < len(tok) and self._keeps_search_conjunction(p, tok, start, i, n):
                i += n
                continue
            continues_scroll = (n > 0 and i + n < len(tok)
                                and self._only_scroll_prefix(p, tok[start:i])
                                and self._starts_scroll(p, tok[i + n:]))
            if n and i + n < len(tok) and not continues_scroll:
                parts.append((start, i))
                start = i = i + n
            elif i > start and after_pause[i] and not in_quotation[i] \
                    and (_starts(tok, i, verbs) or self._starts_scroll(p, tok[i:])
                         or self._starts_window(p, tok[i:])
                         or self._starts_player(p, tok[i:])) \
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
            while a < b and (n := _starts(tok, a, p.fillers)) and not p.controls.press_prefix(tuple(tok[a:b])):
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
                near = next((name for phrase, name in p.verbs if len(phrase) == 1 and _near(tok[a], phrase[0])), None)
                if near is not None:
                    intent, vlen = near, 1
            leading_site = ""
            if intent in ("none", "other") and a < b:
                noun = self._search_noun(p, tok, raw, a, b)
                if noun is not None:
                    intent = "search"
                    vlen, leading_site = noun
            direction, longer = self._scroll(p, tok[a:b])
            if direction is not None or longer:
                intent, vlen = "scroll", 0                   # "andá abajo de todo" is not an `open`
            side, wider = self._window(p, tok[a:b])
            if side is not None or wider:
                intent, vlen = "window", 0
            control, more = self._player(p, tok[a:b])
            if (control is not None or more) and intent not in ("scroll", "window"):
                intent, vlen = "player", 0                   # a video page's own control, where one is in front
            looks_like_command = any(token in p.ordinals or token in p.play_controls for token in tok[a:b])
            if out and (intent == "none" or (intent == "other" and self._is_video_clause(p, out[-1][2])
                                             and not looks_like_command)):
                pi, pv, pt, pr, pa = out[-1]
                lo = a - 1 if a > 0 else a
                out[-1] = (pi, pv, pt + tok[lo:b], pr + raw[lo:b], (pa + " " + text[found[lo].start():found[b - 1].end()]).strip() if b > lo else pa)
                continue
            rest_after = text[found[a + vlen].start():found[b - 1].end()] if a + vlen < b else ""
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
    def _scroll(p: _Pack, toks: list[str]) -> tuple[str | None, bool]:
        """(direction, could still get longer) for these words: ("down", True) is "bajá", which
        a "bajá un poco" may still complete; (None, False) is not a scroll phrase at all."""
        words = _content(toks, p.fillers, p.articles)
        if not words:
            return None, False
        direction = next((d for w, d in p.scroll if w == words), None)
        longer = any(len(w) > len(words) and w[:len(words)] == words for w, _ in p.scroll)
        if direction is not None:
            return direction, longer
        grammar_direction, grammar_longer = p.scroll_grammar.match(words)
        return grammar_direction, longer or grammar_longer

    @staticmethod
    def _starts_scroll(p: _Pack, toks: list[str]) -> bool:
        """Whether a scroll phrase begins with the first of these words."""
        words = _content(toks, p.fillers, p.articles)
        if not words:
            return False
        if any(words[:len(phrase)] == phrase for phrase, _ in p.scroll):
            return True
        return p.scroll_grammar.match(words).direction is not None

    @staticmethod
    def _window(p: _Pack, toks: list[str]) -> tuple[str | None, bool]:
        """(side, could still get longer) for these words: (None, True) is the beginning of a
        phrase ("ventana"), which a "ventana a la izquierda" may still complete; (None, False) is
        not a window phrase at all."""
        words = _content(toks, p.fillers, p.articles)
        if not words:
            return None, False
        side = next((s for w, s in p.window if w == words), None)
        longer = any(len(w) > len(words) and w[:len(words)] == words for w, _ in p.window)
        return side, longer

    @staticmethod
    def _starts_window(p: _Pack, toks: list[str]) -> bool:
        """Whether a window phrase begins with the first of these words."""
        words = _content(toks, p.fillers, p.articles)
        return bool(words) and any(words[:len(phrase)] == phrase for phrase, _ in p.window)

    @staticmethod
    def _starts_player(p: _Pack, toks: list[str]) -> bool:
        """Whether a player-control phrase begins with the first of these words."""
        words = _content(toks, p.fillers, p.articles)
        return bool(words) and any(words[:len(phrase)] == phrase for phrase, _ in p.player)

    @staticmethod
    def _player(p: _Pack, toks: list[str]) -> tuple[str | None, bool]:
        """(control, could still get longer) for these words, the way a scroll phrase is read:
        ("play", True) is "pausá", which a "pausá el video" may still complete."""
        words = _content(toks, p.fillers, p.articles)
        if not words:
            return None, False
        control = next((c for w, c in p.player if w == words), None)
        longer = any(len(w) > len(words) and w[:len(words)] == words for w, _ in p.player)
        return control, longer

    @staticmethod
    def _whole_player(p: _Pack, clauses: list) -> str | None:
        """The player control a whole one-clause request asks for, or None."""
        if len(clauses) != 1 or clauses[0][0] != "player":
            return None
        control, _ = Router._player(p, clauses[0][2])
        return control

    # ---------------------------------------------------------------- targets
    @staticmethod
    def _clean(p: _Pack, tok: list[str]) -> list[str]:
        """The words that name the target: possessive markers, generic page phrases, request
        qualifiers, leading articles, generic head nouns and trailing fillers gone."""
        tok = [_POSSESSIVE.sub("", token) for token in tok]
        tok = _strip_phrases(tok, p.page_words)
        tok = _strip_phrases(tok, p.target_noise)
        while tok and tok[0] in p.articles:
            tok = tok[1:]
        tok = [t for t in tok if t not in p.app_words]
        while tok and tok[0] in p.articles:
            tok = tok[1:]
        while tok and (n := _ends(tok, p.fillers)):
            tok = tok[:-n]
        return tok

    @staticmethod
    def _domain_site(p: _Pack, tok: list[str]) -> str | None:
        """A site URL when the words spell its domain ("youtube punto com" -> youtube)."""
        for i in range(len(tok) - 2):
            if tok[i + 1] in p.spoken_dots:
                url = config()["host_sites"].get(tok[i] + "." + tok[i + 2])
                if url:
                    return url
        return None

    @staticmethod
    def _site_named(folded: list[str]) -> tuple[int, int, str] | None:
        """(start, length, url) for the longest known site named in these words, when we know
        how to search it; None otherwise."""
        best: tuple[int, int, str] | None = None
        for name, url in config()["sites"].items():
            parts = name.split()
            n = len(parts)
            for i in range(len(folded) - n + 1):
                if folded[i:i + n] == parts and site_search_url(url, "q") is not None:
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
            if quoted.has_quotation(before) or self._dictates(p, tok[:i]):
                continue
            query_text = playback.strip_question_frame(p, before)
            query, _ = playback.query(p, query_text.split(), keep_articles=True)
            if query:
                return query, site[2]

        return None

    @staticmethod
    def _dictates(p: _Pack, tokens: list[str]) -> bool:
        """Whether these folded words open a recipe whose free text is dictated to the end."""
        start = 0
        while start < len(tokens) and (width := _starts(tokens, start, p.fillers)):
            start += width

        return any(free and words and tuple(tokens[start:start + len(words)]) == words
                   for words, free, _lines, _tail in p.recipes)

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
        from . import privacy
        if not url or privacy.is_private(url, None):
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
        if not tok:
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
        if name in idx:                                       # an installed app
            if closed or not self._has_longer_name(name, idx):
                return READY, _app_line(idx[name])
            return WAIT, None
        core = " ".join(t for t in tok if t not in p.articles and t not in p.folder_words)
        if core in p.folders and self._is_folder(p.folders[core]):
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
            longer = any(k.startswith(name + " ") for k in sites)
            if closed or not longer:
                return READY, f'open_url "{sites[name]}"'
            return WAIT, None
        url = self._domain_site(p, tok)
        if url:
            return READY, f'open_url "{url}"'
        if not closed:
            return WAIT, None
        if len(name) >= 5:                                    # a misheard name, once nothing more is coming
            hit = self._apps_resolve(name, cutoff=0.8, prefix=False)
            if hit is not None:
                return READY, _app_line(hit[0])
            import difflib
            close = difflib.get_close_matches(name, list(sites), n=1, cutoff=0.85)       # "mercado libra"
            if close:
                return READY, f'open_url "{sites[close[0]]}"'
        return BRAIN, None

    @staticmethod
    def _nth(p: _Pack, words: list[str]) -> int:
        """Which of the results on screen the words ask for ("el primer video" -> 1, "the last
        one" -> -1), or 0 when they are not an ordinal followed only by words for a result."""
        rest = [t for t in words if t not in p.articles]
        if rest and rest[0] in p.ordinals and all(t in p.result_words for t in rest[1:]):
            return p.ordinals[rest[0]]
        return 0

    # ---------------------------------------------------------------- scroll
    def _scroll_step(self, p: _Pack, tok: list[str], closed: bool) -> tuple[str, str | None]:
        """(status, line) for a scroll clause. Ready the moment its words are one whole phrase,
        like an app name; the beginning of a longer phrase ("bajá") waits for a close."""
        direction, longer = self._scroll(p, tok)
        if direction is None:
            return (BRAIN if closed else WAIT), None
        if longer and not closed:
            return WAIT, None
        return READY, f"scroll {direction}"

    def _window_step(self, p: _Pack, tok: list[str], closed: bool) -> tuple[str, str | None]:
        """(status, line) for a window clause, the way a scroll clause is decided: ready when its
        words are one whole phrase; the beginning of a longer one waits for a close."""
        side, longer = self._window(p, tok)
        if side is None:
            return (BRAIN if closed else WAIT), None
        if longer and not closed:
            return WAIT, None
        return READY, f"window {side}"

    # ---------------------------------------------------------------- public
    def resolve(self, words: str, code: str) -> str | None:
        """The action line for a spoken name ("google calendar", "notas"), ignoring what the user
        has taught: this is what a taught name is made to point at."""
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

        Every pack is tried, because the phrase carries no verb for the language to be recognised
        by and a two-word utterance is often matched to the wrong one.
        """
        toks = [L.fold(t) for t in _TOKEN.findall(text)]
        if not toks:
            return False
        return any(self._repeat_in(self.pack(other), toks) for other in L.available())

    def _repeat_in(self, p: _Pack, toks: list[str]) -> bool:
        """Whether these folded words are one of this pack's repeat phrases, fillers aside."""
        start = 0
        while start < len(toks) and (n := _starts(toks, start, p.fillers)):
            start += n
        rest = toks[start:]
        return any(tuple(rest[:len(phrase)]) == phrase and self._only_fillers(p, rest[len(phrase):])
                   for phrase in p.repeat)

    def point_shape(self, text: str, code: str) -> str | None:
        """The mark a request asks for when it asks to be shown something, or None.

        "Where is the export button", "show me where to click", "resaltá el botón de enviar": the
        request names a thing to point at, so it is answered with a mark and nothing is pressed.
        Every pack is tried, because such a phrase carries no verb for the language to be found by.
        """
        toks = [L.fold(t) for t in _TOKEN.findall(text)]
        if not toks:
            return None
        for other in (code, *[c for c in L.available() if c != code]):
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

    def language(self, text: str, code: str) -> str:
        """The language whose pack understands the command's verb: the detected one when it
        does, else the first other pack that does (language detection on three words is often
        wrong, and a brand name can pull it anywhere)."""
        cl = self.clauses(text, code)
        if not cl or cl[0][0] != "none":
            return code
        for other in L.available():
            if other != code:
                oc = self.clauses(text, other)
                if oc and oc[0][0] != "none":
                    return other
        return code

    def task_like(self, text: str, code: str) -> bool:
        """Whether these words ask for more than one thing on the screen in front: a question to
        answer, something of the user's to find ("my profile"), text to carry somewhere. Such a
        request is planned as a whole, by the planner, instead of being decided one click at a
        time by the selector (which once pressed Edit > Copy for "copy the text of the page and
        paste it in a new document" and called it done)."""
        p = self.pack(self.language(text, code))
        tok = [L.fold(t) for t in _TOKEN.findall(text)]
        if any(c[0] == "ask" for c in self.clauses(text, p.code)):
            return True
        return any(tuple(tok[i:i + len(m)]) == m for m in p.task_markers for i in range(len(tok) - len(m) + 1))

    def account_like(self, text: str, code: str) -> bool:
        """Whether these words ask to sign in or create an account, whatever else they say. Such a
        request is always planned whole: the fields it fills and the control it presses are not one
        click the selector can pick, and the control that finishes it is confirmed by the runtime."""
        p = self.pack(self.language(text, code))
        tok = [L.fold(t) for t in _TOKEN.findall(text)]
        return any(tuple(tok[i:i + len(m)]) == m for m in p.account_words for i in range(len(tok) - len(m) + 1))

    @staticmethod
    def _sort_how(p: _Pack, tok: list[str]) -> str:
        """"low" or "high" when the whole clause only asks for results in that price order,
        "" otherwise."""
        words = list(_content(tok, p.fillers, p.articles))
        core = tuple(_strip_phrases(words, p.sort_frames))
        if not core:
            return ""
        for how, phrases in p.sort_words.items():
            if core in phrases:
                return how
        return ""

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
        if any(step.intent == "goal" for step in steps):
            return True
        if any(step.control for step in steps):
            return False
        open_steps = [s for s in steps if s.status != READY]
        return bool(open_steps) and (len(open_steps) >= 2 or any(
            s.intent == "ask" or self.task_like(s.text, code) or self.account_like(s.text, code)
            for s in open_steps))

    def _recipe(self, p: _Pack, text: str) -> tuple | None:
        """The action lines of the known task this whole sentence asks for, or None."""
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
                if len(rest) <= len(tail) or tuple(rest[-len(tail):]) != tail:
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

    def _math(self, p: _Pack, text: str, code: str, site: str | None) -> list[Step] | None:
        """A sentence that ends in arithmetic (runtime/mathrule.py): the user is told the result,
        and when the sentence opens the calculator or asks for it there, it is typed into it too."""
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
        opens = 'open_app "Calculator"'
        calculator = bool(steps) and steps[-1].line == opens and all(s.status == READY for s in steps)
        if steps and not calculator:
            return None                               # something else is asked before it: the usual way
        answer = 'answer "' + m.said.replace('"', "'") + '"'
        if calculator or m.in_app:
            lines = (() if calculator else (opens,)) + ("key escape", "key escape", f'type "{m.typed}"', answer)
        else:
            lines = (answer,)
        return steps + [Step(len(steps), "math", READY, None, said, recipe=lines)]

    def parse(self, text: str, code: str, final: bool = False, quiet_ms: float = 0.0, site: str | None = None) -> list[Step]:
        """site: the URL of the page already in front when the command started (so "buscame una
        licuadora", said while Mercado Libre is open, searches there). A clause said with "until I
        tell you to stop" is one line run again and again, when the rules resolve the rest of it to
        a line that may repeat."""
        if parse_goal(text, code) is not None or routing.phrases(code).is_game(text):
            return [Step(0, "goal", BRAIN if final else WAIT, None, text)]
        code = self.language(text, code)
        steps = self._parse(text, code, final, quiet_ms, site)
        return [self._repeating(step, code, site, final or step.index < len(steps) - 1) for step in steps]

    def _repeating(self, step: Step, code: str, site: str | None, closed: bool) -> Step:
        """The step as one line repeated until the user says stop, or the step as it was."""
        rest = without_until(step.text.split(), self.pack(code).until)
        if rest is None:
            return step

        said = " ".join(rest)
        settings = config().get("repeat") or {}
        resolved = self._parse(said, code, closed, 0.0, site)
        folded = tuple(L.fold(word) for word in rest)
        pack = self.pack(code)
        if closed and folded in pack.bare_scroll:
            resolved = [Step(step.index, "scroll", READY, f"scroll {settings.get('bare_scroll', 'down')}", said)]
        if closed:
            for cut in range(1, len(folded)):          # "scrolleá hacia abajo": the bare word and which way
                way = pack.scroll_ways.get(folded[cut:])
                if way and folded[:cut] in pack.bare_scroll:
                    resolved = [Step(step.index, "scroll", READY, f"scroll {way}", said)]
        if len(resolved) != 1 or resolved[0].status != READY:
            return step

        line = repeatable_line(resolved[0].recipe or (resolved[0].line,), settings.get("lines") or ())
        if line is None:
            return step

        return Step(step.index, resolved[0].intent, READY, line, said, repeat=True)

    def _parse(self, text: str, code: str, final: bool, quiet_ms: float, site: str | None) -> list[Step]:
        p = self.pack(code)
        context = playback.PlaybackContext(p, _SITES)
        if not final and self._dictates(p, [L.fold(token) for token in _TOKEN.findall(text)]):
            return [Step(0, "none", WAIT, None, text)]
        cl = self.clauses(text, code)
        requests = [p.controls.request(_control_words(p, tokens)) for _, _, tokens, _, _ in cl]
        has_control_request = len(cl) == 1 and bool(requests[0])
        if final and not has_control_request:
            control = self._whole_player(p, cl)
            if control and player_key(site, control):
                return [Step(0, "player", READY, _player_line(control), text)]
            lines = self._recipe(p, text)
            if lines:
                return [Step(0, "recipe", READY, None, text, recipe=lines)]
        if final:
            trailing = self._trailing_search(p, text)
            if trailing is not None:
                query, url = trailing
                line = site_search_url(url, query)
                if line:
                    return [Step(0, "search", READY, f'open_url "{line}"', text)]
            if not has_control_request:
                sums = self._math(p, text, code, site)
                if sums:
                    return sums
        soft = quiet_ms >= config().get("soft_close_ms", 160)
        steps: list[Step] = []
        opened = False                       # an earlier clause of this command opened something
        browser = False                      # ... and what it opened was a browser
        for i, (intent, vlen, tok, raw, after) in enumerate(cl):
            last = i == len(cl) - 1
            closed = final or not last
            said = " ".join(raw)
            private_intent = False
            prefix = self._leading_site(p, tok, 0, min(vlen, len(tok))) if vlen else None
            leading_site = prefix[1] if prefix and prefix[0] < vlen else None
            if (intent == "other" and playback.matches_media_verb(p, tok[:vlen])
                    and playback.media_request(context, tok[vlen:], allow_site=True)):
                intent = "play"
            elif intent == "open" and playback.media_request(context, tok[vlen:]):
                intent = "play"
            ordinal_request = intent == "other" and self._nth(p, tok[vlen:])
            if requests[i] is not None and not ordinal_request:
                steps.append(Step(i, "control", BRAIN if closed else WAIT, None, said, control=requests[i]))
                continue
            remembered = ""
            follow = 0
            domain = _DOMAIN.search(after) if intent in ("open", "want") else None
            extra = self._clean(p, tok[vlen:]) if domain else []
            if domain and len(extra) > domain.group(1).count(".") + 1:
                domain = None             # "open example.com in a new tab": more is asked than going there
            how = self._sort_how(p, tok) if closed and intent not in ("search", "play") and not domain else ""
            ordered = site_sort_url(self._results_page(steps, site), how) if how else None
            people = (self._people_step(p, tok, raw, vlen, after, site, closed, intent)
                      if intent in ("open", "want", "search", "none") else None)
            if people is not None:
                # "buscame el perfil de X en Y": one address, the way the site's search is built,
                # so "y abrí el primero" keeps working on the results it leaves.
                status, line = people
            elif ordered:
                # "sort by lowest price", "show me the cheapest", on a shop whose way of ordering is
                # known: the same results in that order, by their address, with nothing to click.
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
                if status == BRAIN and not closed:
                    status = WAIT                             # a soft close never gives up on a clause
            elif intent == "search":
                keep_articles = (playback.is_play_site(leading_site, _SITES)
                                 or playback.is_play_site(site, _SITES))
                q, video = playback.query(
                    p, playback.without_web(p, after.split()), keep_articles=keep_articles)
                destination = leading_site or (config().get("play_site") if video else site)
                here = site_search_url(destination, q) if q else None
                named = playback.named_site_search(context, after) if q else None
                named_url, _ = playback.split_named_site(context, _TOKEN.findall(after)) if q else (None, [])
                private_search = (_is_private_search_url(named_url) or _is_private_search_url(leading_site)
                                  or (not named_url and not leading_site and _is_private_search_url(site)))
                if not (closed and q):
                    status, line = (BRAIN if closed else WAIT), None
                elif private_search:
                    status, line = BRAIN, None
                elif named is not None:                       # a site named in the clause wins over the one in front
                    status, line = READY, f'open_url "{named}"'
                elif here:                                    # search inside the site that is open
                    status, line = READY, f'open_url "{here}"'
                elif browser:                                 # a browser is open and nothing else: a web search
                    status, line = READY, 'open_url "' + config()["search_url"].format(q=urllib.parse.quote_plus(q)) + '"'
                elif opened or site:                          # something is open but we do not know how it searches
                    status, line = BRAIN, None
                else:
                    status, line = READY, 'open_url "' + config()["search_url"].format(q=urllib.parse.quote_plus(q)) + '"'
                if status == BRAIN:
                    private_intent = private_search
            elif intent == "play":
                # "play X" is a search for X where things are played, and then its first result.
                named_url, words = playback.split_named_site(context, _TOKEN.findall(after))
                q = playback.play_query(p, words)
                rest = [t for t in tok[vlen:] if t not in p.articles]
                there = None
                if q and named_url:
                    there = site_search_url(named_url, q)
                elif q and leading_site:
                    there = site_search_url(leading_site, q)
                elif q and site:
                    there = site_search_url(site, q) or (None if _is_private_search_url(site)
                                                        else site_search_url(config().get("play_site"), q))
                elif q and not (opened and not site):
                    there = site_search_url(config().get("play_site"), q)
                private_play = (_is_private_search_url(named_url) or _is_private_search_url(leading_site)
                                or (not named_url and not leading_site
                                    and (_is_private_search_url(site)
                                         or _is_private_search_url(config().get("play_site")))))
                if not q or (rest and (rest[0] in p.ordinals or rest[0] in p.play_controls)):
                    # "play", "play the first one", "play the next song": the player on screen decides
                    status, line = (BRAIN if closed else WAIT), None
                    private_intent = private_play and closed
                elif not closed:
                    status, line = WAIT, None
                elif tuple(rest) in p.play_generic and not named_url and not leading_site and not site:
                    # "play music", with nothing playing anywhere: the Mac's own player, not a search for the word
                    status, line = READY, f'open_app "{config().get("play_app", "Music")}"'
                elif there:
                    status, line, follow = READY, f'open_url "{there}"', 1
                else:
                    status, line = BRAIN, None
                    private_intent = private_play
            elif intent == "scroll":
                status, line = self._scroll_step(p, tok[vlen:], closed)
            elif intent == "window":
                status, line = self._window_step(p, tok[vlen:], closed)
            elif intent == "player":
                control, more = self._player(p, tok[vlen:])
                if control and player_key(site, control) and (closed or not more):
                    status, line = READY, _player_line(control)
                else:
                    status, line = (BRAIN if closed else WAIT), None
            else:
                status, line = (BRAIN if closed else WAIT), None
            ordinal = 0
            if status != READY and intent in ("open", "want", "other", "play"):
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
            step_intent = "none" if intent == "want" and status != READY else ("open" if intent == "want" else intent)
            steps.append(Step(i, step_intent, status, line, said, ordinal,
                              remembered if status == READY else "", follow if status == READY else 0,
                              is_private=private_intent))
        return steps
