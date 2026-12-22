from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from . import wire

REQUESTS = (wire.LearnedList, wire.LearnedExport, wire.LearnedImport)

type LearnedRequest = wire.LearnedList | wire.LearnedExport | wire.LearnedImport


def handle_learned(request: LearnedRequest, send: Callable[[object], object]) -> None:
    """Write or take a file of learned skills when it is asked for, and answer with what is known by app."""
    try:
        send(_known(_shared(request)))
    except (OSError, ValueError) as error:   # an unsafe file, one with nothing in it, or a store another process holds
        send(wire.Error(str(error), False))


def _shared(request: LearnedRequest) -> int | None:
    from .world.exchange import read_shared, write_shared

    if isinstance(request, wire.LearnedExport):
        return len(write_shared(request.path).skills)
    if isinstance(request, wire.LearnedImport):
        return len(read_shared(request.path).skills)

    return None


def _known(shared: int | None) -> wire.Learned:
    """How many skills of the person can run in each app, the app with more of them first, and how many more can run
    because they came with Freefall."""
    from .world import layers, store

    world = store.load()
    counted = Counter(skill.app for skill in world.skills.values() if skill.is_trusted)
    names = {app.bundle: app.name for app in world.apps.values() if app.name}
    apps = [wire.LearnedApp(names.get(bundle, bundle), skills) for bundle, skills in counted.items()]

    shipped = sum(skill.is_trusted for name, skill in layers.load().skills.items() if name not in world.skills)

    return wire.Learned(store.location(), tuple(sorted(apps, key=_place)), shipped, shared)


def _place(app: wire.LearnedApp) -> tuple[int, str]:
    return -app.skills, app.name.casefold()
