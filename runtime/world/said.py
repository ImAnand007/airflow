from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping

from ..actions import Action
from ..actiontext import escape
from ..lang import available, document, fold
from .controls import CONTENT_KINDS
from .parameters import FIELD_KINDS, named_values
from .phrasing import captured, naming_words, places, spoken, template
from .schema import Episode, Performed

# "play {text}" would take any sentence that starts with its verb, whatever it asks to play.
MIN_NAMING_WORDS = 2


def is_said(value: str, request: str) -> bool:
    """Whether a sentence holds a value word for word."""
    return bool(places([word.folded for word in spoken(value)], [word.folded for word in spoken(request)]))


def worded(value: str, holes: Mapping[str, str]) -> str | None:
    """A value as the request says it, "Trip to {name}" when a shorter value is part of it.

    Args:
        value: One of the values with a hole.
        holes: The name of the hole of each value.

    Returns:
        The value with the hole in it, or None when the words around the hole would not stay as they are.
    """
    core = _core(value, holes)
    if core is None:
        return "{" + holes[value] + "}"

    is_plain = " ".join(word.text for word in spoken(value)) == value
    return with_holes(value, {core: holes[core]}) if is_plain else None


def with_holes(request: str, holes: Mapping[str, str]) -> str | None:
    """The request with a hole in place of each value, or None unless each was said once, word for word.

    Args:
        request: What the user said.
        holes: The name of the hole of each value.
    """
    texts = [word.text for word in spoken(request)]
    folded = [word.folded for word in spoken(request)]
    for value, name in holes.items():
        if _core(value, holes) and is_said(value, request):
            continue                         # "the trip to Lima" is said by its hole for "Lima"
        said = [word.folded for word in spoken(value)]
        found = places(said, folded)
        is_word_for_word = " ".join(said) == fold(" ".join(value.split()))
        if len(found) != 1 or not is_word_for_word:
            return None
        taken = slice(found[0], found[0] + len(said))
        texts[taken] = folded[taken] = ["{" + name + "}"]

    return " ".join(texts)


def said_values(episode: Episode) -> frozenset[str]:
    """The names of controls that are values: the user said them as one ("the chat with Ana") and not to say
    what to do, or they repeat the row that led to them.

    No said name is one when the other words would not say enough: "show the sidebar" asks for that one thing.
    """
    steps = [step for step in episode.steps if step]
    actions = [step.action for step in steps]
    repeated = _repeated(actions)
    if episode.lang not in available():
        return repeated

    names = {label: kind for label, kind in _pressed(steps, episode.request) if _is_value(label, episode)}
    others = named_values(actions)
    holes = {fold(value): name for value, name in {**others, **names}.items() if is_said(value, episode.request)}
    ask = with_holes(episode.request, holes)

    return repeated.union(names) if ask is not None and says_enough(ask, episode.lang) else repeated


def says_enough(ask: str, lang: str) -> bool:
    """Whether the words around the holes say what is asked for, and not only what to do with a value."""
    literal = tuple(word for run in template(ask)[0] for word in run)

    return len(naming_words(literal, lang)) >= MIN_NAMING_WORDS


def listed(lang: str, *names: str) -> set[str]:
    """The folded words of these lists of a language."""
    fast = document(lang)["fast"]

    return {fold(str(word)) for name in names for word in fast.get(name) or ()}


def _core(value: str, values: Iterable[str]) -> str | None:
    """The shortest of the values that is one part of this one, None for a value that stands by itself."""
    whole = [word.folded for word in spoken(value)]
    parts = [part for part in values if 0 < len(spoken(part)) < len(whole) and is_said(part, value)]

    return min(parts, key=len, default=None)


def _repeated(actions: Iterable[Action]) -> frozenset[str]:
    """The controls named like a row or a link the task went through: the switch "Wi-Fi" behind the row "Wi-Fi"."""
    rows: set[str] = set()
    found: set[str] = set()
    for action in actions:
        if action.kind in CONTENT_KINDS:
            rows.add(fold(action.label))
        elif action.kind not in FIELD_KINDS and fold(action.label) in rows:
            found.add(action.label)

    return frozenset(found)


def _pressed(steps: Iterable[Performed], request: str) -> Iterator[tuple[str, str]]:
    """The controls that were pressed, up to a row or a link nobody said: what is behind one belongs to that place.

    One named like a typed text that did not bring it up is the app's own: the button "Done" of a note titled "Done".
    """
    typed: set[str] = set()
    shown: set[str] = set()
    for step in steps:
        action = step.action
        if action.kind in CONTENT_KINDS and not is_said(action.label, request):
            return
        is_own = fold(action.label) in typed and f'{action.kind} "{escape(action.label)}"' not in shown
        if action.label and action.kind not in FIELD_KINDS and not is_own:
            yield action.label, action.kind
        if action.verb == "type":
            typed.add(fold(action.text or ""))
        shown.update(step.appeared if typed else ())


def _is_value(label: str, episode: Episode) -> bool:
    """Whether a control's name stands in the sentence where a name does, and could be another one next time."""
    ask = with_holes(episode.request, {label: "name"})
    values = captured(ask, episode.request, episode.lang) if ask is not None else None
    if values is None or _nouns(episode.lang) & {word.folded for word in spoken(label)}:
        return False

    (before, after), _ = template(ask)
    determiners = listed(episode.lang, "determiners")
    if not naming_words(before, episode.lang) or determiners.intersection(after[:1]):
        return False                         # the verb of the sentence: "share the photo"

    # "a new folder", "and save" and "the sidebar" say what it is; "the Taxes" says what it is called.
    not_before_a_name = listed(episode.lang, "conjunctions", "indefinite_articles")
    if values["name"].islower():
        not_before_a_name |= determiners

    return before[-1] not in not_before_a_name


def _nouns(lang: str) -> set[str]:
    return set(map(fold, (document(lang)["fast"].get("deixis") or {}).get("nouns", ())))
