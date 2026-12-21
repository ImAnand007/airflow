from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import axtree, reuse, screencache
from runtime import target as command_target
from runtime.desktopstate import NotificationMetadata
from runtime.desktopstate.guard import REVISION_KEY, RecordedRevision
from tests.support.revisions import WINDOW, Reader, Streams, counting_ax


class RacingWatch:
    def __init__(self, watch, on_structural_check) -> None:
        self._watch = watch
        self._on_structural_check = on_structural_check

    @property
    def alive(self) -> bool:
        return self._watch.alive

    @property
    def is_structured(self) -> bool:
        return self._watch.is_structured

    def mark(self) -> int:
        return self._watch.mark()

    def has_reported(self, mark: int) -> bool:
        return self._watch.has_reported(mark)

    def observe_read(self, snapshot, window, mark):
        baseline = self._watch.observe_read(snapshot, window, mark)
        self._on_structural_check()
        return baseline


class RacingReads:
    def __init__(self, cache: screencache.ScreenCache, streams: Streams) -> None:
        self._cache = cache
        self._streams = streams
        self.emitted = False
        self.published_revision = False

    def watch(self, pid: int) -> RacingWatch:
        return RacingWatch(self._cache.watch(pid), self._emit_once)

    def store(self, pid: int, snapshot, mark: int | None = None,
              read_at: float | None = None) -> None:
        self.published_revision = snapshot.stats.get(REVISION_KEY) is not None
        self._cache.store(pid, snapshot, mark, read_at)

    def fresh(self, pid: int, window: str | None = None):
        return self._cache.fresh(pid, window)

    def _emit_once(self) -> None:
        if self.emitted:
            return

        self.emitted = True
        self._streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()
    yield
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()


def test_a_kept_read_captures_its_revision_before_the_stale_check_and_publishes_it_attached() -> None:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    reads = RacingReads(cache, streams)
    reader = Reader(counting_ax())

    snapshot = reuse.capture(reader, reads, menus=False)

    recorded = snapshot.stats.get(REVISION_KEY)
    assert isinstance(recorded, RecordedRevision)
    assert reads.published_revision
    assert not recorded.token.still_matches(cache.state)
