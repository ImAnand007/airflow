from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..lang import document
from . import store
from .explore import asks_to_learn, explore
from .schema import App, World

if TYPE_CHECKING:
    from ..live import LiveCommand
    from ..live_types import LiveReport


def turn(command: LiveCommand, text: str, lang: str, report: LiveReport) -> LiveReport | None:
    """Learn the app in front when the whole sentence asks for it; None for any other sentence."""
    if not asks_to_learn(text, lang) or not store.is_enabled():
        return None

    command._drain()
    is_overheard = command.addressing.ignores(text, (), False)
    is_held = command.halted or command.ex.stop.is_set() or command.ex.dry_run or command.guide.is_active()
    if is_overheard or is_held:
        return command._local_answer(report, "")

    effects = _visited(command, lang)
    is_stopped = command.ex.stop.is_set()

    return command._local_answer(report, "" if is_stopped else document(lang)["world"]["learned" if effects else "nothing"])


def _visited(command: LiveCommand, lang: str) -> dict[str, tuple[str, ...]]:
    front = command.session.reader.front() or {}
    bundle, name = str(front.get("bundle_id") or ""), str(front.get("name") or "")
    effects = explore(command.ex, lambda: command.session._read_front(None), command.session.reader.pump,
                      command.ex.stop.is_set, bundle, lang=lang)
    if effects:
        store.update(lambda world: _with_effects(world, App(bundle, name), effects))

    return effects


def _with_effects(world: World, app: App, effects: dict[str, tuple[str, ...]]) -> World:
    known = world.apps.get(app.bundle, app)
    kept = {line: shown for line, shown in known.effects.items() if line not in effects}

    return replace(world, apps={**world.apps, app.bundle: replace(known, effects={**kept, **effects})})
