from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import pairwise

from ..actions import Action
from ..savemenu import SAVE_SHORTCUT
from .parameters import arguments_for
from .schema import Episode, Performed, Skill


@dataclass(frozen=True)
class Part:
    app: str                                 # bundle id; "" while only a gap was seen
    steps: tuple[Performed | None, ...] = ()  # None where a step could not be kept
    line: Action | None = None               # a `run` or `open_app` line that already says all of this part


def split(episode: Episode, skills: Mapping[str, Skill]) -> list[Part]:
    """A task as the skills that ran in it, the apps it opened and, between them, the steps taken in one app.

    A line that opens the app of the skill after it is left out, unless the task began with it: there it names
    that app by its bundle id, and says that the request does not depend on the app in front.
    """
    parts: list[Part] = []
    for entry in _entries(episode, skills):
        if isinstance(entry, Part):
            parts.append(entry)
        elif parts and parts[-1].line is None:
            parts[-1:] = _joined(parts[-1], entry)
        else:
            parts.append(Part(entry.app if entry else "", (entry,)))

    kept: list[Part] = []
    for part, following in pairwise([*parts, None]):
        if kept and _only_saves_again(kept[-1], part):
            continue
        if not _is_implied(part, following):
            kept.append(part)
        elif part is parts[0]:
            kept.append(Part(part.app, line=Action("open_app", text=part.app)))

    return kept


def _entries(episode: Episode, skills: Mapping[str, Skill]) -> Iterator[Part | Performed | None]:
    ran, place = list(episode.ran), 0
    while place < len(episode.steps):
        step = episode.steps[place]
        found = next((index for index, line in enumerate(ran) if _is_at(line, episode, place, skills)), None)
        if found is not None:
            skill = skills[ran[found].text or ""]
            taken = episode.steps[place:place + len(skill.steps)]
            yield Part(skill.app, taken, Action("run", text=skill.name, arguments=ran[found].arguments))
            place += len(taken)
            del ran[:found + 1]
            continue

        is_opening = step is not None and step.action.verb == "open_app"
        yield Part(step.app, line=Action("open_app", text=step.action.text)) if is_opening else step
        place += 1


def _is_at(line: Action, episode: Episode, place: int, skills: Mapping[str, Skill]) -> bool:
    """Whether the steps from this place on are the ones a `run` line stands for."""
    skill = skills.get(line.text or "")
    if skill is None:
        return False
    steps = episode.steps[place:place + len(skill.steps)]

    return arguments_for(skill, tuple(step and step.action for step in steps)) == line.arguments


def _joined(part: Part, step: Performed | None) -> tuple[Part, ...]:
    """The part with one more step, or a new part next to it when the step was taken in another app."""
    if step is None or part.app in ("", step.app):
        return (Part(step.app if step else part.app, (*part.steps, step)),)

    # A gap may have been in either app, so it spoils both.
    return part, Part(step.app, (None, step) if part.steps[-1] is None else (step,))


def _only_saves_again(before: Part, part: Part) -> bool:
    """Whether a part saves what the one before it saved last: a model asks for the save that a skill already does."""
    ending = before.steps[-1:] if before.app == part.app else ()

    return bool(part.steps) and bool(ending) and all(map(_is_a_save, (*ending, *part.steps)))


def _is_a_save(step: Performed | None) -> bool:
    return step is not None and step.action.verb == "key" and step.action.text == SAVE_SHORTCUT


def _is_implied(part: Part, following: Part | None) -> bool:
    """Whether a line only opens the app of the skill after it, which that skill does by itself."""
    is_opening = part.line is not None and part.line.verb == "open_app"

    return is_opening and following is not None and following.app == part.app
