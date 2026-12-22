from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
from itertools import product

from ..actionpatterns import QUOTED
from ..actions import Action
from ..grounding import words as folded_words
from ..lang import available
from ..relevance.tokens import command_words, words
from ..snapshot import quote_field
from ..textformat import formats_nothing, names_its_text
from .commands import item_of
from .controls import KEYBOARD_VERBS
from .fields import PLACEHOLDER, fill
from .phrasing import captured, naming_words
from .prefix import Prefix, prefixes
from .schema import App, Request, Skill, World
from .wording import captured_alike

STEM_CHARACTERS = 4                          # joins the forms of one word: "create" and "creating"
MAX_SKILLS_SHOWN = 30
MAX_EFFECTS_SHOWN = 8
MAX_CONTROLS_SHOWN = 4                       # of each effect
MAX_COMMANDS_SHOWN = 4
MAX_STEPS_CHARACTERS = 200                   # of the steps that stand in for a missing description


def known(world: World, transcript: str, lang: str, bundle: str) -> tuple[Action, ...] | None:
    """The lines that carry out the whole sentence, when exactly one learned request says the same.

    One learned with these very words comes before those that say it in others.

    Args:
        world: What has been learned.
        transcript: What the user said.
        lang: The language it was said in.
        bundle: The app in front, "" when it could not be read. A request learned with its app in front is
            not known from another one, unless it names its app.

    Returns:
        The lines with the user's values in them, or None when the sentence is new, asks for anything
        more, can be read in two ways or needs a skill that is not proven.
    """
    readings = _readings(world, Prefix(transcript), lang, bundle)

    return readings.pop() if len(readings) == 1 else None


def known_prefix(world: World, transcript: str, lang: str, bundle: str) -> tuple[str, tuple[Action, ...]] | None:
    """The longest first part of a sentence that a learned request says, and the lines that carry it out.

    None when the whole sentence is known or when it, or a longer part of it, can be read in two ways.
    """
    if _readings(world, Prefix(transcript), lang, bundle):
        return None

    for prefix in prefixes(transcript, lang):
        readings = _readings(world, prefix, lang, bundle)
        if readings:
            return (prefix.text, readings.pop()) if len(readings) == 1 else None

    return None


def relevant(world: World, request: str, bundle: str, limit: int = MAX_SKILLS_SHOWN) -> tuple[Skill, ...]:
    """The trusted skills that share words with the sentence, the best first; the app in front breaks a tie."""
    said = _said(request)
    asked: dict[str, set[str]] = {}
    for known_request in world.requests:
        for line in known_request.lines:
            asked.setdefault(line.text or "", set()).update(_stems(known_request.ask) & said)

    def rank(skill: Skill) -> tuple[int, bool, int, str]:
        shared = asked.get(skill.name, set()) | said & (_stems(skill.name) | _stems(skill.does))
        return -len(shared), skill.app != bundle, -skill.wins, skill.name

    useful = (skill for skill in world.skills.values() if skill.is_trusted and not _only_types(skill))
    ranked = sorted((rank(skill), skill.name) for skill in useful)

    return tuple(world.skills[name] for (shared, *_), name in ranked[:limit] if shared)


def _only_types(skill: Skill) -> bool:
    """Whether it types where the keyboard happens to be, which a line of the planner does on the field it means."""
    return all(step.verb in KEYBOARD_VERBS and not step.kind for step in skill.steps)


def catalog(skills: tuple[Skill, ...], apps: Mapping[str, App]) -> str:
    """One line per skill: the `run` line that starts it, what it does and the app it acts in."""
    return "\n".join(_entry(skill, apps.get(skill.app)) for skill in skills)


def effects_note(app: App, request: str) -> str:
    """What the lines of an app that share words with the request brought up, the closest first and after the line
    that leads to it, one per line: `press button "New" -> button "Save"`."""
    said = _said(request)
    shared = {line: len(said & _names(line, *controls)) for line, controls in app.effects.items()}
    latest_first = [line for line in reversed(app.effects) if shared[line]]
    wanted: dict[str, set[str]] = {}
    for line in sorted(latest_first, key=lambda line: -shared[line])[:MAX_EFFECTS_SHOWN]:
        for way in _ways_to(line, app):
            wanted.setdefault(way, said | _names(line))
        wanted.setdefault(line, said)
    entries = [f"{line} -> {', '.join(_closest(app.effects[line], names))}" for line, names in wanted.items()]

    return "\n".join(entries[:MAX_EFFECTS_SHOWN])


def commands_note(world: World, request: str, bundle: str) -> str:
    """The commands that share words with the request, in the menus of the apps it names and that are not in front:
    `press menu "File > New" (cmd+n, Editor)`. A read of the app in front lists its own."""
    named = [app for app in world.apps.values() if app.bundle != bundle and _names_app(request, app)]
    found = [entry for app in named for entry in _commands_for(request, app)]
    closest = sorted(found, key=lambda entry: -entry[0])[:MAX_COMMANDS_SHOWN]

    return "\n".join(line for _, line in closest)


def _readings(world: World, said: Prefix, lang: str, bundle: str) -> set[tuple[Action, ...]]:
    """The lines of every request that says the same: only of the person's own when there is any, then only of those
    with these very words."""
    here = [request for request in world.requests
            if request.lang == lang and _can_run(request, world.skills) and _is_meant_here(request, world, bundle)]
    for is_shipped, heard in product((False, True), (captured, captured_alike)):
        found = [(request, heard(request.ask, said.text, lang)) for request in here if request.is_shipped == is_shipped]
        readings = {tuple(fill(line, values) for line in _needed(request.lines, world.skills))
                    for request, values in found if values is not None and said.holds(values.values())}
        if readings:
            return readings

    return set()


def _can_run(request: Request, skills: Mapping[str, Skill]) -> bool:
    has_place = any(not PLACEHOLDER.search(argument) for line in request.lines for argument in line.arguments)
    if has_place and not request.wins:
        return False                         # a place nobody said is tried once more by the planner
    if names_its_text(request.ask, request.lang) and formats_nothing(_steps(request.lines, skills)):
        return False                         # learned from a task that pressed the format with nothing selected

    return bool(request.lines) and all(line.verb == "open_app" or _is_runnable(line, skills.get(line.text or ""))
                                       for line in request.lines)


def _steps(lines: tuple[Action, ...], skills: Mapping[str, Skill]) -> Iterator[Action]:
    for line in lines:
        skill = skills.get(line.text or "") if line.verb == "run" else None
        yield from (line,) if skill is None else skill.steps


def _is_runnable(line: Action, skill: Skill | None) -> bool:
    if line.verb != "run" or skill is None:
        return False

    return skill.is_proven and len(line.arguments) == len(skill.parameters)


def _is_meant_here(request: Request, world: World, bundle: str) -> bool:
    first = request.lines[0]
    if first.verb == "open_app":
        return True
    app = world.skills[first.text or ""].app

    return app == bundle or app in world.apps and _names_app(request.ask, world.apps[app])


def _names_app(sentence: str, app: App) -> bool:
    name = folded_words(app.name)

    return bool(name) and f" {name} " in f" {folded_words(sentence)} "


def _needed(lines: tuple[Action, ...], skills: Mapping[str, Skill]) -> tuple[Action, ...]:
    """The lines without a first one that only opens the app of the skill after it, which that skill does."""
    opening, *others = lines
    is_implied = (opening.verb == "open_app" and bool(others) and others[0].verb == "run"
                  and skills[others[0].text or ""].app == opening.text)

    return tuple(others) if is_implied else lines


def _ways_to(line: str, app: App) -> list[str]:
    """The first line that brought up the control this one acts on, as a tab of a pane that another tab opens."""
    return [way for way, brought_up in app.effects.items() if line.removeprefix("press ") in brought_up][:1]


def _closest(controls: tuple[str, ...], said: set[str]) -> list[str]:
    return sorted(controls, key=lambda control: not said & _names(control))[:MAX_CONTROLS_SHOWN]


def _entry(skill: Skill, app: App | None) -> str:
    line = Action("run", text=skill.name, arguments=tuple("{" + name + "}" for name in skill.parameters)).line()
    does = quote_field(skill.does) or "; ".join(step.line() for step in skill.steps)[:MAX_STEPS_CHARACTERS]

    return f"{line}  {does} ({quote_field(app.name if app else skill.app)})"


def _commands_for(request: str, app: App) -> Iterator[tuple[int, str]]:
    """The commands of an app that share words with what a request says besides its name, and how many."""
    said = _said(f" {folded_words(request)} ".replace(f" {folded_words(app.name)} ", " "))
    for label, shortcut in app.commands.items():
        if shared := len(said & _stems(item_of(label))):
            line = Action("press", kind="menu", label=label).line()
            yield shared, f"{line} ({quote_field(shortcut)}, {quote_field(app.name)})"


@lru_cache(maxsize=4096)
def _stems(text: str) -> frozenset[str]:
    return frozenset(word[:STEM_CHARACTERS] for word in words(PLACEHOLDER.sub(" ", text)))


def _said(request: str) -> set[str]:
    """The stems of the words of a sentence that name something in any language: an app may not speak the user's."""
    naming = (word for word in command_words(request) if all(naming_words((word,), lang) for lang in available()))

    return {word[:STEM_CHARACTERS] for word in naming}


def _names(*lines: str) -> frozenset[str]:
    """The stems of what is quoted in these lines: the verb and the kind of a control say nothing about a request."""
    return _stems(" ".join(name for line in lines for name in QUOTED.findall(line)))
