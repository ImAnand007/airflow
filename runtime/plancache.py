"""A memory of plans that worked: the second time the same request is asked in the same place,
the agent goes straight to where it ended instead of planning again.

The cloud planner is the slow path. When it walks several screens for a request such as "go to my
profile" on a site, the page it lands on (or the fixed lines it ran) is worth keeping, so the same
request in the same place is answered at once. The memory is keyed by (request, place, language,
app), lives in one JSON file on the Mac, and holds nothing that depends on the user's own words: a
plan that typed, pasted or copied text, named an element or a point, or ended in a failure is
never kept.

`place` is a site's host ("github.com") or an app's bundle id; `request` is folded and stripped of
the language's fillers and courtesy words at both ends. A plan older than a month, or one whose
place, app or page no longer matches what is in front, is not used. A request that says the same
thing with the language's equivalent phrases is the same key; any other difference plans again.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from . import environment, support
from . import lang as L
from .actions import Action, ParseError, parse_line

FILE_NAME = "plans.json"
VERSION = 2
MAX_PLANS = 300
EXPIRY_IN_DAYS = 30

# Punctuation carries no meaning for a request, so it becomes a space before the words are matched.
_PUNCTUATION = re.compile(r"[^\w\s]+")
# A request that shows either of these is not remembered: it may be a code, an email or a handle.
_SECRET = re.compile(r"@|\d{6,}")
# A query value this long and purely alphanumeric is one-time state (a session or a token), not a
# page worth returning to.
_TOKEN = re.compile(r"^[A-Za-z0-9]{24,}$")
# Query parameters that only say where the visitor came from; the page is the same without them.
_TRACKING_EXACT = {"ref", "source", "fbclid", "gclid"}
_TRACKING_PREFIX = ("utm_", "ref_")
# The verbs a fixed plan may never carry: text may be the user's own, an element id or a point
# means nothing tomorrow, and a drag can move a file.
_UNSAFE_VERBS = frozenset({"press", "open", "menu", "type", "paste", "copy", "copy_page", "select_text",
                           "drag", "erase", "confirm", "answer", "note", "draw", "look", "long",
                           "scroll", "open_path"})
# The only keys a fixed plan may replay: opening the location bar and opening a new window or tab.
# Everything else is left out, so a plan can never repeat a destructive key, press Enter or send a
# combo on its own.
_SAFE_KEYS = frozenset({"cmd+l", "cmd+n", "cmd+t"})
# The statuses an action can end with and still count as having happened. `noop` is how the
# executor reports a line that has nothing to do (`done`, `wait`, `read`), so it must not stop a
# plan being learnt; everything else (failed, refused, stopped, stale, a dry run) does.
_OK_STATUS = {"done", "noop"}

_FILLERS: dict[str, list[tuple[str, ...]]] = {}
_EQUIVALENTS: dict[str, list[tuple[tuple[str, ...], tuple[str, ...]]]] = {}


@dataclass
class Plan:
    request: str                 # the request as the user said it, normalised
    place: str                   # where it was asked: a site's host or an app's bundle id
    lang: str
    kind: str                    # "url": the request ends on a page; "lines": a fixed sequence
    app: str = ""                # the bundle id in front when it was learnt, for context validation
    url: str = ""
    lines: tuple[str, ...] = ()
    uses: int = 0
    made: str = ""               # ISO date
    last: str = ""               # ISO date of the last use


def _place(value: str | None) -> str:
    return (value or "").strip()


def _fillers(lang: str) -> list[tuple[str, ...]]:
    """The language's fillers and courtesy words, as folded word tuples, longest first.

    Read from the pack so the logic stays free of Spanish or English words. An unknown language
    has none, so a request is still normalised (just without stripping).
    """
    if lang not in _FILLERS:
        try:
            fast = L.load(lang).fast or {}
        except KeyError:
            fast = {}
        phrases = {tuple(L.fold(str(p)).split()) for p in fast.get("fillers") or []}
        _FILLERS[lang] = sorted((p for p in phrases if p), key=len, reverse=True)
    return _FILLERS[lang]


def _equivalents(lang: str) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """The language's equivalent phrases, longest first, as folded words and what they mean.

    Read from the pack so the logic stays free of Spanish or English words. An unknown language
    has none, so a request keeps its own words.
    """
    if lang not in _EQUIVALENTS:
        try:
            fast = L.load(lang).fast or {}
        except KeyError:
            fast = {}
        mapping = fast.get("recall_equivalents") or {}
        pairs = [(tuple(L.fold(str(phrase)).split()), tuple(L.fold(str(replacement)).split()))
                 for phrase, replacement in mapping.items()]
        _EQUIVALENTS[lang] = sorted((p for p in pairs if p[0] and p[1]),
                                    key=lambda pair: len(pair[0]), reverse=True)
    return _EQUIVALENTS[lang]


def _apply_equivalents(tokens: list[str], lang: str) -> list[str]:
    """The request's words with every equivalent phrase replaced by the words it means."""
    for phrase, replacement in _equivalents(lang):
        tokens = _replace_phrase(tokens, phrase, replacement)
    return tokens


def _replace_phrase(tokens: list[str], phrase: tuple[str, ...], replacement: tuple[str, ...]) -> list[str]:
    """The words with every run equal to `phrase` replaced by `replacement`, in one pass."""
    size = len(phrase)
    replaced: list[str] = []
    index = 0
    while index < len(tokens):
        if tuple(tokens[index:index + size]) == phrase:
            replaced.extend(replacement)
            index += size
            continue
        replaced.append(tokens[index])
        index += 1
    return replaced


def normalise(request: str, lang: str) -> str:
    """The key a request is stored and looked up by: folded, punctuation-free, single-spaced,
    with the language's equivalent phrases applied and its fillers removed from both ends."""
    toks = _PUNCTUATION.sub(" ", L.fold(request or "")).split()
    toks = _apply_equivalents(toks, lang)
    phrases = _fillers(lang)
    changed = True
    while changed and toks:
        changed = False
        for phrase in phrases:
            n = len(phrase)
            if len(toks) >= n and tuple(toks[:n]) == phrase:
                toks, changed = toks[n:], True
                break
            if len(toks) >= n and tuple(toks[-n:]) == phrase:
                toks, changed = toks[:-n], True
                break
    return " ".join(toks)


def place_of(url: str | None, bundle_id: str | None) -> str:
    """Where a request was asked: the URL's host without `www.`, else the bundle id, else ""."""
    if url:
        host = (urlsplit(url if "://" in url else "https://" + url).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            return host
    return _place(bundle_id)


def _is_tracking(name: str) -> bool:
    low = name.lower()
    return low in _TRACKING_EXACT or any(low.startswith(p) for p in _TRACKING_PREFIX)


def _clean_url(url: str) -> str | None:
    """The URL as it should be remembered, or None when it is one-time state.

    Tracking parameters are dropped first, then what is left is refused if a query value is a
    long token or the fragment is long: those pages differ for every visit and are not a place to
    return to. A URL that is not an http(s) page is not a destination either.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return None
    if len(parts.fragment) > 40:
        return None
    params = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in params if not _is_tracking(k)]
    if any(_TOKEN.match(v) for _, v in kept):
        return None
    if len(kept) == len(params):
        return urlunsplit(parts)
    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       urlencode(kept, quote_via=quote), parts.fragment))


def _is_navigation(verb: str, text: str | None) -> bool:
    """Whether one action moves through pages, so a URL plan can be built from it."""
    if verb in ("press", "open_url", "back", "forward", "scroll", "tab"):
        return True
    return verb == "key" and text == "enter"


def _is_replayable(action: Action) -> bool:
    """Whether one action line can run again tomorrow, in the same place, without asking."""
    if action.verb in _UNSAFE_VERBS:
        return False
    if action.target is not None or action.start is not None or action.end is not None:
        return False
    if action.verb == "key" and (action.text or "") not in _SAFE_KEYS:
        return False
    if action.verb == "tab" and action.text == "close":
        return False
    if action.verb == "open_url":
        return _clean_url(action.text or "") is not None
    return True


def _is_replayable_lines(lines: tuple[str, ...]) -> bool:
    if not lines:
        return False
    for line in lines:
        try:
            action = parse_line(line)
        except ParseError:
            return False
        if action is None or not _is_replayable(action):
            return False
    return True


def _to_dict(plan: Plan) -> dict:
    return {"request": plan.request, "place": plan.place, "lang": plan.lang, "kind": plan.kind,
            "app": plan.app, "url": plan.url, "lines": list(plan.lines), "uses": plan.uses,
            "made": plan.made, "last": plan.last}


def _from_dict(data) -> Plan | None:
    """One stored entry back to a Plan, or None when the entry is malformed."""
    if not isinstance(data, dict):
        return None
    try:
        request, place = str(data["request"]), str(data["place"])
        lang, kind = str(data["lang"]), str(data["kind"])
        uses = int(data.get("uses") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    lines = data.get("lines") or []
    if not isinstance(lines, list):
        return None
    return Plan(request=request, place=place, lang=lang, kind=kind,
                app=str(data.get("app") or ""), url=str(data.get("url") or ""),
                lines=tuple(str(x) for x in lines), uses=uses,
                made=str(data.get("made") or ""), last=str(data.get("last") or ""))


def configured_path() -> str:
    """The plans file path: FREEFALL_PLANS when set, else the Freefall app-support file."""
    chosen = environment.variable("PLANS")
    if chosen:
        return os.path.expanduser(chosen)

    return support.user_file(FILE_NAME)


class PlanCache:
    """The plans of one Mac, at `path` or FREEFALL_PLANS or the app-support default.

    The plans are held in recency order: the most recently learnt or used last, so the least
    recently used are the ones dropped when the cache is full and `forget_last` is a pop.
    """

    def __init__(self, path: str | None = None, clock=None):
        self.path = os.path.expanduser(path) if path else configured_path()
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._plans = self._read()

    # ---------------------------------------------------------------- storage
    def _read(self) -> list[Plan]:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return []
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return []
        entries = data.get("plans")
        if not isinstance(entries, list):
            return []
        return [plan for plan in (_from_dict(e) for e in entries) if plan is not None][-MAX_PLANS:]

    def _write(self) -> None:
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".plans-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": VERSION, "plans": [_to_dict(p) for p in self._plans]},
                          f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _now(self) -> date:
        now = self._clock()
        if isinstance(now, datetime):
            return now.date()
        if isinstance(now, date):
            return now
        return date.fromisoformat(str(now))

    def _today(self) -> str:
        return self._now().isoformat()

    # ---------------------------------------------------------------- keys
    def _key(self, request: str, place: str, lang: str) -> tuple[str, str, str]:
        return normalise(request, lang), _place(place), lang

    @staticmethod
    def _key_of(plan: Plan) -> tuple[str, str, str, str]:
        return plan.request, _place(plan.place), plan.lang, _place(plan.app)

    # ---------------------------------------------------------------- public
    def lookup(self, request: str, place: str, lang: str, app: str = "") -> Plan | None:
        """The plan for this request, place, language and app, or None.

        A stored request matches when it normalises to the same words, including the language's
        equivalent phrases; any other difference fails closed and the request is planned again.
        """
        self._prune()
        place, app = _place(place), _place(app)
        wanted = normalise(request, lang)
        for plan in self._plans:
            if (_place(plan.place) == place and plan.lang == lang and _place(plan.app) == app
                    and plan.request == wanted):
                return plan
        return None

    def learn(self, request: str, place: str, lang: str, actions: list[dict],
              start_url: str | None, end_url: str | None, app: str = "") -> Plan | None:
        """Remember what just happened in `app`, when it is worth it, and return the Plan or None.

        `actions` is what the agent reports: dicts with a `line` (an action line) and a `status`.
        A plan is only learnt when every action finished (`done`, or `noop` for a line that had
        nothing to do), when the request shows nothing secret and when no action typed, pasted or
        copied text, named an element or a point, dragged, or did something destructive.
        """
        acts = [a for a in (actions or [])
                if isinstance(a, dict) and str(a.get("line") or "").strip()]
        if not acts or not _place(place) or _SECRET.search(request or ""):
            return None
        parsed = []
        for entry in acts:
            if entry.get("status") not in _OK_STATUS:
                return None
            try:
                action = parse_line(str(entry["line"]))
            except ParseError:
                return None
            if action is None:
                return None
            parsed.append(action)
        plan = self._build(request, place, lang, parsed, start_url, end_url, app)
        if plan is None:
            return None
        self._store(plan)
        return plan

    def used(self, plan: Plan) -> None:
        """Count one use of a plan and persist; the plan becomes the most recent."""
        target = next((p for p in self._plans if p is plan), None)
        if target is None:
            target = next((p for p in self._plans if self._key_of(p) == self._key_of(plan)), None)
        if target is None:
            return
        target.uses += 1
        target.last = self._today()
        self._plans.remove(target)
        self._plans.append(target)
        self._write()

    def forget(self, request: str, place: str, lang: str, app: str = "") -> bool:
        """Drop the plans for the normalised key in one app, and say whether any was dropped."""
        wanted = (*self._key(request, place, lang), _place(app))
        kept = [p for p in self._plans if self._key_of(p) != wanted]
        if len(kept) == len(self._plans):
            return False
        self._plans = kept
        self._write()
        return True

    def forget_last(self) -> Plan | None:
        """Drop the plan used or learnt most recently ("that was wrong") and return it."""
        if not self._plans:
            return None
        plan = self._plans.pop()
        self._write()
        return plan

    def items(self) -> list[Plan]:
        """Every plan, least recently used first."""
        return list(self._plans)

    def clear(self) -> int:
        """Forget every plan and say how many there were."""
        entries = len(self._plans)
        self._plans = []
        self._write()
        return entries

    # ---------------------------------------------------------------- internals
    def _build(self, request: str, place: str, lang: str, parsed: list, start_url: str | None,
               end_url: str | None, app: str) -> Plan | None:
        """The Plan for what the actions did, or None when they are not worth remembering."""
        request, place, today = normalise(request, lang), _place(place), self._today()
        app = _place(app)
        if parsed and all(_is_navigation(a.verb, a.text) for a in parsed) and end_url:
            end = _clean_url(end_url)
            start = _clean_url(start_url) if start_url else None
            if end is not None and end != (start or "") and place_of(end, None) == place:
                return Plan(request=request, place=place, lang=lang, kind="url", app=app,
                            url=end, uses=0, made=today, last=today)
        if all(_is_replayable(action) for action in parsed):
            return Plan(request=request, place=place, lang=lang, kind="lines", app=app,
                        lines=tuple(action.line() for action in parsed), uses=0, made=today, last=today)
        return None

    def _prune(self) -> None:
        """Drop what can no longer be replayed from memory; the file catches up on the next write."""
        self._plans = [plan for plan in self._plans if self._is_valid(plan)]

    def _is_valid(self, plan: Plan) -> bool:
        """Whether a stored plan still describes the place, app and page it was learnt in."""
        if self._is_expired(plan) or not _place(plan.place):
            return False
        if plan.kind == "url":
            return _clean_url(plan.url) == plan.url and place_of(plan.url, None) == _place(plan.place)
        return plan.kind == "lines" and _is_replayable_lines(plan.lines)

    def _is_expired(self, plan: Plan) -> bool:
        try:
            last = date.fromisoformat(plan.last)
        except ValueError:
            return True
        return (self._now() - last).days > EXPIRY_IN_DAYS

    def _store(self, plan: Plan) -> None:
        """Put a plan at the end (most recent), replacing one with the same key, and persist."""
        key = self._key_of(plan)
        self._plans = [p for p in self._plans if self._key_of(p) != key]
        self._plans.append(plan)
        if len(self._plans) > MAX_PLANS:
            self._plans = self._plans[-MAX_PLANS:]
        self._write()


def clear_stored_plans(path: str | None = None) -> int:
    """Clear the plans file at path or the configured location and return how many plans it held."""
    target = configured_path() if path is None else os.path.expanduser(path)
    if not target or not os.path.exists(target):
        return 0

    return PlanCache(target).clear()
