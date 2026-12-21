from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..lang import document
from . import store
from .commands import commands
from .explore import asks_to_learn, explore
from .schema import App, World

if TYPE_CHECKING:
    from ..live import LiveCommand
    from ..live_types import LiveReport
    from ..snapshot import Snapshot


def turn(command: LiveCommand, text: str, lang: str, report: LiveReport) -> LiveReport | None:
    """Learn the app in front when the whole sentence asks for it; None for any other sentence."""
    if not asks_to_learn(text, lang) or not store.is_enabled():
        return None

    command._drain()
    is_overheard = command.addressing.ignores(text, (), False)
    is_held = command.halted or command.ex.stop.is_set() or command.ex.dry_run or command.guide.is_active()
    if is_overheard or is_held:
        return command._local_answer(report, "")

    app = _explored(command, lang)
    has_news = bool(app.effects or app.commands)
    try:
        if has_news:
            store.update(lambda world: _with_map(world, app))
    except (OSError, ValueError) as error:
        command.notify("error", message=f"what was learned could not be saved: {error}")
        return command._local_answer(report, "")

    answer = document(lang)["world"]["learned" if has_news else "nothing"]

    return command._local_answer(report, "" if command.ex.stop.is_set() else answer)


def _explored(command: LiveCommand, lang: str) -> App:
    front = command.session.reader.front() or {}
    bundle, name = str(front.get("bundle_id") or ""), str(front.get("name") or "")

    def look() -> Snapshot:
        return command.session._read_front(None)

    in_menus = commands(look(), bundle)
    effects = explore(command.ex, look, command.session.reader.pump, command.ex.stop.is_set, bundle, lang=lang)

    return App(bundle, name, effects, in_menus)


def _with_map(world: World, app: App) -> World:
    known = world.apps.get(app.bundle, app)
    kept = {line: shown for line, shown in known.effects.items() if line not in app.effects}
    whole = replace(known, effects={**kept, **app.effects}, commands=app.commands or known.commands)

    return replace(world, apps={**world.apps, app.bundle: whole})
