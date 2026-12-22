from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from itertools import pairwise
from pathlib import PurePosixPath

from ..actions import Action
from ..grounding import words
from ..lang import available, document, fold
from ..redaction.spoken_secrets import mask_secrets
from .controls import CONTENT_KINDS
from .parameters import TEXT_NAMES, unused
from .phrasing import NUMBER, captured, hole_for, phrases, spoken, template
from .privacy import PERSONAL, is_content, mentions
from .said import folders_at, is_said, listed, says_enough, with_holes, with_names, worded
from .schema import Episode, Request, Skill

MAX_PLACE_WORDS = 4                          # of a place in an app: "Privacy & Security", not the title of a message

_DIGITS = re.compile(r"\d+")


def template_of(episode: Episode, lines: list[Action | None], skills: Mapping[str, Skill]) -> Request | None:
    """The user's sentence as a template of these lines, or None when it does not say all that was done.

    A place the task only went through is not in the sentence: it stays in the lines as it is, without a win
    until the same words lead there again. The row of "my package" may be another one next time.
    """
    if not lines or None in lines or episode.lang not in available():
        return None

    values = {value for line in lines for value in line.arguments}
    places = _places(episode, values)
    holes = with_names(_holes(lines, skills, places), episode)
    ask = with_holes(episode.request, holes)
    said = {value: worded(value, holes) for value in holes}
    if ask is None or None in said.values() or not _is_reusable(ask, episode):
        return None

    filled = (replace(line, arguments=tuple(said.get(value, value) for value in line.arguments)) for line in lines)
    return Request(ask, episode.lang, tuple(filled), wins=0 if places & values else 1)


def _places(episode: Episode, values: set[str]) -> set[str]:
    """The values that are rows and links of the app which led to the rest of the task: its way, not its object.

    The last step is what was asked for, and what comes after a value of the user may depend on it.
    """
    places: set[str] = set()
    typed = {step.action.text for step in episode.steps if step.action.verb in TEXT_NAMES and step.action.text}
    for step in episode.steps[:-1]:
        action, label = step.action, step.action.label
        if action.verb in TEXT_NAMES or label in values and is_said(label, episode.request):
            break
        is_short = len(label.split()) <= MAX_PLACE_WORDS
        if action.kind in CONTENT_KINDS and is_short and not (is_content(label) or mentions(label, typed)):
            places.add(label)

    return places


def _holes(lines: list[Action], skills: Mapping[str, Skill], places: set[str]) -> dict[str, str]:
    """The name of the hole each value leaves in the sentence, the same one wherever the value is used."""
    holes: dict[str, str] = {}
    for line in lines:
        names = skills[line.text].parameters if line.verb == "run" else ()
        for value, name in zip(line.arguments, names, strict=True):
            if value not in places:
                holes.setdefault(value, unused(hole_for(value, name), holes.values()))

    return holes


def _is_reusable(ask: str, episode: Episode) -> bool:
    """Whether the template says what is wanted, takes back its own sentence and hides nothing it depended on."""
    if PERSONAL.search(ask) or mask_secrets(episode.request, episode.lang)[1]:
        return False

    labels = " ".join(step.action.label for step in episode.steps)
    is_exact = captured(ask, episode.request, episode.lang) is not None
    is_dated = not _dates(labels, episode.lang) <= _dates(episode.request, episode.lang)
    depends = is_dated or _depends_on_the_screen(ask, episode.lang) or not _is_accounted_for(ask, episode)

    return is_exact and not depends and says_enough(ask, episode.lang)


def _dates(text: str, lang: str) -> set[str]:
    return {*_DIGITS.findall(text), *(listed(lang, "weekdays", "months") & set(words(text).split()))}


def _depends_on_the_screen(ask: str, lang: str) -> bool:
    """Whether it points at something ("that button", "the last tab") or calls a value by what it is ("a folder")."""
    deixis = document(lang)["fast"].get("deixis") or {}
    pointers = {*map(fold, deixis.get("words", ())), *listed(lang, "search_references", "ordinals")}
    pointers -= listed(lang, "articles")
    nouns, articles = set(map(fold, deixis.get("nouns", ()))), listed(lang, "indefinite_articles")
    runs, names = template(ask)
    is_common = any(run and run[-1] in articles and not name.startswith(NUMBER)
                    for run, name in zip(runs[:-1], names, strict=True))

    # "The newest message" is another one next time, and "toggle" asks for the state that is not there.
    is_of_the_moment = any(map(phrases(lang, "world", "momentary").occurs_in, runs))

    # After a value, "it" and "that" are about the value.
    is_pointed = any(word in pointers and noun in nouns for run in runs[1:] for word, noun in pairwise(run))
    return is_common or is_pointed or is_of_the_moment or not pointers.isdisjoint(runs[0])


def _is_accounted_for(ask: str, episode: Episode) -> bool:
    """Whether the steps used every folder, name and number of the sentence: a place that was open already or
    a volume that was close to the one asked for may not be so next time. An app is said by the name the
    system shows or by the one its identifier ends in, which no language changes."""
    used = " ".join(f"{step.app_name} {step.action.label} {step.action.text}" for step in episode.steps)
    places = {str(PurePosixPath(step.action.text or "").parent) for step in episode.steps}
    used = " ".join([used, *folders_at(places, episode.lang)])
    apps = {word for step in episode.steps for word in words(step.app.rpartition(".")[2]).split()}
    folders = listed(episode.lang, "folders")
    said = [word for word in spoken(ask)[1:] if not word.text.startswith("{")]
    named = [word.text for word in said if word.text[0].isupper() or word.folded in folders
             or any(map(str.isdigit, word.text))]

    return set(words(" ".join(named)).split()) <= {*words(used).split(), *(apps - folders)}
