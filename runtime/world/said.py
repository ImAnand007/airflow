from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from pathlib import PurePosixPath

from ..actions import Action
from ..actiontext import escape
from ..lang import available, document, fold
from .controls import CONTENT_KINDS
from .parameters import FIELD_KINDS, named_values
from .phrasing import captured, hole_for, naming_words, places, spoken, template
from .schema import Episode, Performed

# "play {text}" would take any sentence that starts with its verb, whatever it asks to play.
MIN_NAMING_WORDS = 2
MAX_PHRASE_WORDS = 2                         # before the name in a phrase: "trip to"


def is_said(value: str, request: str) -> bool:
    """Whether a sentence holds a value word for word."""
    return bool(places([word.folded for word in spoken(value)], [word.folded for word in spoken(request)]))


def name_in(value: str, episode: Episode) -> str:
    """The name in a value that says more: the file of a path, or the one in a phrase of the sentence, "Lima" of
    "Trip to Lima" in "plan the trip to Lima".

    In a phrase, only after a determiner and only for what several things of the task are named after. The words
    of a text that was written once are the user's, and are not kept.
    """
    if "/" in value:
        return _file_in(value, episode)

    sentence, words = spoken(episode.request), spoken(value)
    found = places([word.folded for word in words], [word.folded for word in sentence])
    if len(found) != 1 or not found[0]:
        return value

    is_phrase = sentence[found[0] - 1].folded in listed(episode.lang, "determiners", "indefinite_articles")
    first = next((place for place in range(len(words)) if sentence[found[0] + place].text[0].isupper()), 0)
    is_name = all(word.text[0].isupper() for word in sentence[found[0] + first:found[0] + len(words)])

    name = value[words[first].start:words[-1].end]
    written = [step.action.text or "" for step in episode.steps if step and step.action.verb == "type"]
    is_shared = sum(is_said(name, text) for text in written) > 1

    return name if is_phrase and is_name and is_shared and first <= MAX_PHRASE_WORDS else value


def with_names(holes: Mapping[str, str], episode: Episode) -> dict[str, str]:
    """The holes with the name in each value as one of its own, under the same name as the value."""
    named: dict[str, str] = {}
    for value, name in holes.items():
        said = name_in(value, episode)
        named[value] = named.setdefault(said, named.get(value, name if said == value else hole_for(said, name)))

    return named


def worded(value: str, holes: Mapping[str, str]) -> str | None:
    """A value as the request says it, "Trip to {name}" when only a name in it has the hole.

    Args:
        value: One of the values with a hole.
        holes: The name of the hole of each value and of the name in it.

    Returns:
        The value with the hole in it, or None when the words around the hole would not stay as they are.
    """
    core = _core(value, holes)
    if core is None:
        return "{" + holes[value] + "}"
    if "/" in value:
        folder, slash, file = value.rpartition("/")
        return folder + slash + file.replace(core, "{" + holes[core] + "}", 1)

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
        if _core(value, holes):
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
    ask = with_holes(episode.request, with_names(holes, episode))

    return repeated.union(names) if ask is not None and says_enough(ask, episode.lang) else repeated


def says_enough(ask: str, lang: str) -> bool:
    """Whether the words around the holes say what is asked for, and not only what to do with a value."""
    literal = tuple(word for run in template(ask)[0] for word in run)

    return len(naming_words(literal, lang)) >= MIN_NAMING_WORDS


def listed(lang: str, *names: str) -> set[str]:
    """The folded words of these lists of a language."""
    fast = document(lang)["fast"]

    return {fold(str(word)) for name in names for word in fast.get(name) or ()}


def folders_at(places: Collection[str], lang: str) -> list[str]:
    """What a language calls the folders that are at these paths."""
    return [str(name) for name, place in document(lang)["fast"]["folders"].items() if place in places]


def _core(value: str, holes: Mapping[str, str]) -> str | None:
    """The name in this value that has its hole, None for a value that is one itself."""
    return next((name for name in holes if holes[name] == holes[value] and len(name) < len(value)), None)


def _file_in(path: str, episode: Episode) -> str:
    """The name of a file as the sentence says it, with or without its extension, else the whole path.

    Only in a folder that every user has: the name of any other one belongs to the user, and is not kept.
    """
    file = PurePosixPath(path)
    is_common = bool(folders_at({str(file.parent)}, episode.lang))

    return next((name for name in (file.name, file.stem) if is_common and is_said(name, episode.request)), path)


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
