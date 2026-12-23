from __future__ import annotations

from ..awaited import depends_on_a_condition
from ..standing import StandingNote
from ..textformat import formats_nothing, names_its_text
from . import match
from .schema import Skill, World

LEADS = ("Learned skills:", "What these lines brought up here before:", "In the menus of apps not in front:")


def skills_to_offer(world: World, request: str, language: str, bundle: str) -> tuple[Skill, ...]:
    """The learned skills a planner is told for a request."""
    needs_a_text = names_its_text(request, language)

    return tuple(skill for skill in match.relevant(world, request, bundle)
                 if not (needs_a_text and formats_nothing(skill.steps)))


def notes_of(world: World, skills: tuple[Skill, ...], request: str, bundle: str) -> list[str]:
    """What is known about a request and the app in front, for the planner's next turn."""
    known = world.apps.get(bundle)

    catalog = match.catalog(skills, world.apps) if skills else ""
    effects = match.effects_note(known, request) if known else ""
    commands = match.commands_note(world, request, bundle)

    notes = zip(LEADS, (catalog, effects, commands), strict=True)

    return [StandingNote(f"{lead}\n{note}") for lead, note in notes if note]


def is_carried_out_here(world: World, request: str, language: str, bundle: str) -> bool:
    """Whether a request, or its first part, is known already, so that it begins with no planner turn."""
    if depends_on_a_condition(request, language):
        return False

    return bool(match.known(world, request, language, bundle)) or \
        match.known_prefix(world, request, language, bundle) is not None
