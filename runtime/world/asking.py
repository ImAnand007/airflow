from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from itertools import pairwise

from ..actions import Action
from ..grounding import words
from ..lang import available, document, fold
from ..redaction.spoken_secrets import mask_secrets
from .parameters import PERSONAL, unused
from .phrasing import NUMBER, captured, is_number, naming_words, places, spoken, template
from .fields import PLACEHOLDER
from .schema import Episode, Request, Skill

# "play {text}" would take any sentence that starts with its verb, whatever it asks to play.
MIN_NAMING_WORDS = 2

_DIGITS = re.compile(r"\d+")


def template_of(episode: Episode, lines: list[Action | None], skills: Mapping[str, Skill]) -> Request | None:
    """The user's sentence as a template of these lines, or None when it does not say all that was done."""
    if not lines or None in lines or episode.lang not in available():
        return None

    holes = _holes(lines, skills)
    ask = _with_holes(episode.request, holes)
    if ask is None or not _is_reusable(ask, episode):
        return None

    filled = (replace(line, arguments=tuple("{" + holes[value] + "}" for value in line.arguments)) for line in lines)
    return Request(ask, episode.lang, tuple(filled), wins=1)


def with_request(requests: tuple[Request, ...], new: Request) -> tuple[Request, ...]:
    """The requests with this one last, in place of the one with the same words: what worked last is what counts.

    One that also opens its app stays as it is: it only was in front already this time.
    """
    def key(request: Request) -> tuple[object, ...]:
        return request.lang, template(request.ask)[0]

    same = next((request for request in requests if key(request) == key(new)), None)
    if same is not None and _program(same)[-len(new.lines):] == _program(new):
        latest = replace(same, wins=same.wins + 1)
    else:
        latest = new

    return (*(request for request in requests if key(request) != key(new)), latest)


def _program(request: Request) -> tuple[Action, ...]:
    """The lines of a request with its holes numbered: a skill that was renamed since is still the same."""
    numbers = {name: str(place) for place, name in enumerate(template(request.ask)[1])}

    return tuple(replace(line, arguments=tuple(PLACEHOLDER.sub(lambda hole: numbers[hole[1]], argument)
                                               for argument in line.arguments)) for line in request.lines)


def _holes(lines: list[Action], skills: Mapping[str, Skill]) -> dict[str, str]:
    """The name of the hole each value leaves in the sentence, the same one wherever the value is used."""
    holes: dict[str, str] = {}
    for line in lines:
        names = skills[line.text].parameters if line.verb == "run" else ()
        for value, name in zip(line.arguments, names, strict=True):
            hole = NUMBER if is_number(value) else name
            holes.setdefault(value, unused(hole, holes.values()))

    return holes


def _with_holes(request: str, holes: dict[str, str]) -> str | None:
    """The request with a hole in place of each value, or None unless each was said once, word for word.

    Args:
        request: What the user said.
        holes: The name of the hole of each value.
    """
    texts = [word.text for word in spoken(request)]
    folded = [word.folded for word in spoken(request)]
    for value, name in holes.items():
        said = [word.folded for word in spoken(value)]
        found = places(said, folded)
        is_word_for_word = " ".join(said) == fold(" ".join(value.split()))
        if len(found) != 1 or not is_word_for_word:
            return None
        taken = slice(found[0], found[0] + len(said))
        texts[taken] = folded[taken] = ["{" + name + "}"]

    return " ".join(texts)


def _is_reusable(ask: str, episode: Episode) -> bool:
    """Whether the template says what is wanted, takes back its own sentence and hides nothing it depended on."""
    if PERSONAL.search(ask) or mask_secrets(episode.request, episode.lang)[1]:
        return False

    labels = " ".join(step.action.label for step in episode.steps)
    is_exact = captured(ask, episode.request, episode.lang) is not None
    is_dated = not _dates(labels, episode.lang) <= _dates(episode.request, episode.lang)
    depends = is_dated or _depends_on_the_screen(ask, episode.lang) or not _is_accounted_for(ask, episode)

    return is_exact and not depends and _says_enough(ask, episode.lang)


def _listed(lang: str, *names: str) -> set[str]:
    fast = document(lang)["fast"]

    return {fold(str(word)) for name in names for word in fast.get(name) or ()}


def _dates(text: str, lang: str) -> set[str]:
    return {*_DIGITS.findall(text), *(_listed(lang, "weekdays", "months") & set(words(text).split()))}


def _depends_on_the_screen(ask: str, lang: str) -> bool:
    """Whether it points at something ("that button", "the last tab") or calls a value by what it is ("a folder")."""
    deixis = document(lang)["fast"].get("deixis") or {}
    pointers = {*map(fold, deixis.get("words", ())), *_listed(lang, "search_references", "ordinals")}
    pointers -= _listed(lang, "articles")
    nouns, articles = set(map(fold, deixis.get("nouns", ()))), _listed(lang, "indefinite_articles")
    runs, names = template(ask)
    is_common = any(run and run[-1] in articles and not name.startswith(NUMBER)
                    for run, name in zip(runs[:-1], names, strict=True))

    # After a value, "it" and "that" are about the value.
    is_pointed = any(word in pointers and noun in nouns for run in runs[1:] for word, noun in pairwise(run))
    return is_common or is_pointed or not pointers.isdisjoint(runs[0])


def _is_accounted_for(ask: str, episode: Episode) -> bool:
    """Whether the steps used every folder and name of the sentence: a place open already may not be next time."""
    used = " ".join(f"{step.app_name} {step.action.label} {step.action.text}" for step in episode.steps)
    folders = _listed(episode.lang, "folders")
    named = [word.text for word in spoken(ask)[1:] if word.text[0].isupper() or word.folded in folders]

    return set(words(" ".join(named)).split()) <= set(words(used).split())


def _says_enough(ask: str, lang: str) -> bool:
    """Whether the words around the holes say what is asked for, and not only what to do with a value."""
    literal = tuple(word for run in template(ask)[0] for word in run)

    return len(naming_words(literal, lang)) >= MIN_NAMING_WORDS
