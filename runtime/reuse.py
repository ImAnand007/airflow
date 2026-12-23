from __future__ import annotations

import dataclasses
import time
from copy import copy
from typing import Protocol

from runtime import axtree
from runtime import target as command_target
from runtime.axtree import Element, Snapshot
from runtime.desktopstate.guard import (
    REVISION_KEY, ReadMark, StructuralWatch, mark_before_read, record_read, record_revision)

READ_UNDER = "read under"
REUSED = "reused"


class Watch(StructuralWatch, Protocol):
    def has_reported(self, mark: int) -> bool: ...


class Reader(Protocol):
    def front(self) -> dict[str, object] | None: ...


class Reads(Protocol):
    def watch(self, pid: int) -> Watch: ...

    def store(self, pid: int, snapshot: Snapshot, mark: int | None = None, read_at: float | None = None) -> None: ...

    def fresh(self, pid: int, window: str | None = None) -> Snapshot | None: ...


@dataclasses.dataclass(frozen=True)
class Conditions:
    actions_count: int
    pinned_window: object


def capture(reader, reads: Reads, menus: bool) -> Snapshot:
    """The app in front, read, or given again from its last read when nothing can have changed.

    A read is given again only while its app, which has been heard before, has sent no
    accessibility notification since the read began (runtime/screencache.py), Airflow has not acted, the same window is pinned and the read
    is young enough. Then it costs no call to the app. An open context menu, and a read of a whole
    page, are always read.

    Args:
        reader: The accessibility reader.
        reads: The app watches and the reads they keep.
        menus: Whether the items of the menu bar are part of the read.

    Returns:
        A snapshot that belongs to the caller: changing it changes nothing that is kept.
    """
    app = reader.front() or {}
    pid = app.get("pid")
    if not pid or not is_enabled() or axtree.is_context_menu_noted() or axtree.is_reading_whole_page():
        return _read_uncached(reader, reads, app, menus)

    window = _kept(reads, pid)
    if window is None:
        window = _read_and_keep(reader, reads, app)

    return with_menus(reader, window) if menus else window


def capture_fresh(reader: Reader, reads: Reads | None, menus: bool = True) -> Snapshot:
    """Read the app in front without reusing a kept tree, carrying its pre-read mark."""
    return _read_uncached(reader, reads, reader.front() or {}, menus)


def is_enabled() -> bool:
    from runtime.fast import config
    return bool((config().get("reads") or {}).get("reuse", True))


def conditions_now() -> Conditions:
    """What a kept read depends on besides its app's notifications."""
    pinned = command_target.current()
    return Conditions(axtree.actions_count(), pinned.window if pinned is not None else None)


def _kept(reads: Reads, pid: int) -> Snapshot | None:
    stored = reads.fresh(pid)
    if stored is None or stored.stats.get(READ_UNDER) != conditions_now():
        return None

    served = _copy(stored)
    served.stats[REUSED] = True
    return served


def _read_uncached(reader: Reader, reads: Reads | None, app: dict[str, object], menus: bool) -> Snapshot:
    read_mark = mark_before_read(reads, app.get("pid"))
    snapshot = axtree.capture(reader, app=app or None, menus=menus)
    record_read(snapshot, read_mark)

    return snapshot


def _read_and_keep(reader, reads: Reads, app: dict) -> Snapshot:
    watch = reads.watch(app["pid"])
    read_mark = ReadMark(watch, watch.mark())
    conditions = conditions_now()
    read_at = time.monotonic()

    snapshot = axtree.capture(reader, app=app, menus=False)
    record_revision(snapshot, watch, start_mark=read_mark.mark)

    # An app that has never said anything may be one that never does: its silence proves nothing.
    if watch.has_reported(read_mark.mark) and _can_be_kept(snapshot):
        kept = _copy(snapshot)
        kept.stats[READ_UNDER] = conditions
        reads.store(app["pid"], kept, read_mark.mark, read_at)

    return snapshot


def _can_be_kept(snapshot: Snapshot) -> bool:
    window_stats = snapshot.stats.get("window") or {}
    return not window_stats.get("error") and not snapshot.context_menu


def _copy(snapshot: Snapshot) -> Snapshot:
    """A read with elements of its own, so that what one holder adds or changes the other never sees."""
    elements = [_copy_element(element) for element in snapshot.elements]
    stats = {"window": snapshot.stats.get("window"), READ_UNDER: snapshot.stats.get(READ_UNDER),
             REVISION_KEY: snapshot.stats.get(REVISION_KEY)}
    return dataclasses.replace(snapshot, app=dict(snapshot.app), elements=elements,
                               texts=list(snapshot.texts), stats=stats)


def _copy_element(element: Element) -> Element:
    cloned = copy(element)
    if element.frame is not None:
        cloned.frame = list(element.frame)

    return cloned


def with_menus(reader: Reader, snapshot: Snapshot) -> Snapshot:
    """A read of a window with the items of its menu bar after its own controls."""
    if snapshot.context_menu:
        return snapshot

    items, menu_stats = axtree.menu_elements(reader, snapshot.app["pid"], snapshot.window, len(snapshot.elements) + 1)
    snapshot.add(items)
    snapshot.stats["menu"] = menu_stats
    return snapshot
