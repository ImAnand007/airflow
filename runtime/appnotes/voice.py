from __future__ import annotations

from contextlib import suppress
from dataclasses import replace
from typing import TYPE_CHECKING

from ..lang import document
from ..recall import access
from ..recall.guard import refuse_sensitive
from ..world import store as world_store
from . import collect, spoken, store
from .schema import AppNote

if TYPE_CHECKING:
    from ..live import LiveCommand


def respond(command: LiveCommand, text: str, lang: str) -> str | None:
    """Keep or forget a rule of the app in front, from the user's own words.

    Returns:
        What to tell the user, "" when the words were not for Freefall, or None for any other sentence.
    """
    rule = spoken.rule(text, lang)
    if rule is None and not spoken.forgets(text, lang):
        return None
    if command.ex.stop.is_set() or command.addressing.ignores(text, (), False):
        return ""

    front = command.session.reader.front() or {}
    note = AppNote(str(front.get("bundle_id") or ""), str(front.get("name") or ""), rule.text if rule else "")
    can_change = access.trusted() and not (command.ex.dry_run or command.guide.is_active())
    if not can_change or not note.app_name or (rule and rule.is_risky):
        return _reply("refused", note, lang)

    return _changed(note, text, lang)


def _changed(note: AppNote, text: str, lang: str) -> str | None:
    try:
        return _keep(note, lang) if note.text else _forget(note, text, lang)
    except collect.NotesFull:
        return _reply("full", note, lang)
    except ValueError:
        return _reply("refused", note, lang)
    except OSError:
        return _reply("unavailable", note, lang)


def _keep(note: AppNote, lang: str) -> str:
    refuse_sensitive("rule", note.text)
    store.save(collect.add(store.load(), note))
    _unlearn(note.bundle_id)

    return _reply("kept", note, lang)


def _forget(front: AppNote, text: str, lang: str) -> str | None:
    notes = store.load()
    last = collect.last(notes, front)
    if last is None:
        return None if spoken.removes(text, lang) else _reply("nothing", front, lang)

    store.save([note for note in notes if note is not last])
    _unlearn(front.bundle_id)

    return _reply("forgotten", replace(front, text=last.text), lang)


def _unlearn(bundle: str) -> None:
    """Drop what was learned in the app: a learned skill runs with no planner, so it would not follow the change."""
    if not world_store.is_enabled():
        return

    with suppress(OSError, ValueError):      # a world that cannot be written does not undo the rule
        world_store.update(lambda world: replace(world, skills={
            name: skill for name, skill in world.skills.items() if skill.app != bundle}))


def _reply(name: str, note: AppNote, lang: str) -> str:
    return document(lang)["rules"]["replies"][name].format(app=note.app_name, rule=note.text)
