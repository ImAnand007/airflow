from __future__ import annotations

import os
import re

from . import hosts
from . import lang as L
from .actions import Action, parse_line
from .files.words import VERBS as FILE_VERBS
from .safety import Risk

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def line_description(line: str, lang: str, label: str = "") -> str | None:
    """One short sentence for an action line, or None when the packs cannot say it."""
    action = parse_line(line)
    return None if action is None else description(action, lang, label)


def description(action: Action, lang: str, label: str = "") -> str | None:
    """The sentence a client shows for one action, built from the language pack."""
    templates = _pack(lang).get("action_descriptions") or {}
    template = templates.get(action.verb)
    if not isinstance(template, str) or not template:
        return None
    values = {"name": _name(action), "host": _host(action.text), "label": " ".join((label or "").split())}
    if any(not values.get(name) for name in _PLACEHOLDER.findall(template)):
        return None
    return template.format(**values)


def confirmation_detail(risk: Risk, lang: str) -> str | None:
    """What a question is about: the control and the app, in a few words."""
    what = " ".join((str(getattr(risk, "what", "") or "")).split())
    app = " ".join((str(getattr(risk, "app", "") or "")).split())
    if what and app:
        template = str(_confirm(lang).get("detail") or "{what} ({app})")
        return template.format(what=what, app=app)
    return what or app or None


def _pack(lang: str) -> dict:
    try:
        return L.load(lang).fast or {}
    except KeyError:
        return L.load("en").fast or {}


def _confirm(lang: str) -> dict:
    try:
        return L.load(lang).confirm or {}
    except KeyError:
        return L.load("en").confirm or {}


def _name(action: Action) -> str:
    text = (action.text or "").strip()
    if action.verb == "open_path" or action.verb in FILE_VERBS:
        return os.path.basename(text.rstrip("/"))
    return text


def _host(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = hosts.canonical_url_host(url)
    except ValueError:
        return ""

    return hosts.match_key(host)
