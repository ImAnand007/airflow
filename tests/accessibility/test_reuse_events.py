from __future__ import annotations

import pytest

import tests.support.axfakes as F
from runtime import axtree, reuse, screencache
from runtime import target as command_target
from runtime.desktopstate import NotificationMetadata, ObservedNotification, RevisionKind


class StructuredObserver:
    def __init__(self, pid: int, starts: bool = True, heard: int = 1) -> None:
        self.pid = pid
        self.starts = starts
        self.heard = heard
        self.last_at = 0.0
        self.listeners = []

    def start(self) -> bool:
        return self.starts

    def stop(self) -> None:
        self.listeners.clear()

    def on_notification(self, listener) -> None:
        self.listeners.append(listener)

    def emit(self, name: str, metadata: NotificationMetadata | None = None) -> None:
        self.heard += 1
        self.last_at += 0.001
        notification = ObservedNotification(self.pid, name, self.last_at, metadata or NotificationMetadata())
        for listener in list(self.listeners):
            listener(notification)


class StructuredObservers:
    def __init__(self, starts: bool = True, heard: int = 1) -> None:
        self.starts = starts
        self.heard = heard
        self.made: list[StructuredObserver] = []

    def __call__(self, pid: int) -> StructuredObserver:
        observer = StructuredObserver(pid, self.starts, self.heard)
        self.made.append(observer)
        return observer

    def latest(self) -> StructuredObserver:
        return self.made[-1]


@pytest.fixture(autouse=True)
def a_quiet_start():
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()
    yield
    axtree.forget_context_menu()
    command_target.clear()


def setup(starts: bool = True, heard: int = 1):
    observers = StructuredObservers(starts=starts, heard=heard)
    reads = screencache.ScreenCache(make_observer=observers)
    ax = F.CountingAX(F.heavy_page())
    return F.FakeReader(ax), ax, reads, observers


def test_visual_animation_does_not_evict_a_cached_ax_tree_in_reuse() -> None:
    reader, ax, reads, observers = setup()
    first = reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    observers.latest().emit(
        "AXValueChanged",
        NotificationMetadata(role="AXProgressIndicator", window="A heavy page"),
    )
    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == calls
    assert second.stats.get(reuse.REUSED)
    assert [element.line() for element in second.elements] == [element.line() for element in first.elements]


def test_animation_in_an_unrelated_window_does_not_evict_this_ax_tree() -> None:
    reader, ax, reads, observers = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    observers.latest().emit(
        "AXValueChanged",
        NotificationMetadata(role="AXProgressIndicator", window="another window"),
    )
    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == calls and second.stats.get(reuse.REUSED)


def test_content_or_selection_change_in_the_same_window_evicts_the_cached_tree() -> None:
    for name in ("AXValueChanged", "AXSelectedRowsChanged", "AXSelectedChildrenChanged"):
        reader, ax, reads, observers = setup()
        reuse.capture(reader, reads, menus=False)
        calls = ax.calls

        observers.latest().emit(name, NotificationMetadata(window="A heavy page"))
        reuse.capture(reader, reads, menus=False)

        assert ax.calls == 2 * calls


def test_content_change_in_an_unrelated_window_does_not_evict_this_ax_tree() -> None:
    reader, ax, reads, observers = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    observers.latest().emit("AXValueChanged", NotificationMetadata(window="another window"))
    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == calls and second.stats.get(reuse.REUSED)


def _resized(first: axtree.Snapshot) -> axtree.Snapshot:
    elements = [dict_replace_frame(element) if index == 0 else element for index, element in enumerate(first.elements)]
    return axtree.Snapshot(app=dict(first.app), window=first.window, elements=elements)


def dict_replace_frame(element: axtree.Element) -> axtree.Element:
    return axtree.Element(
        id=element.id,
        role=element.role,
        kind=element.kind,
        label=element.label,
        frame=[1.0, 2.0, 300.0, 44.0],
    )


def test_observed_resize_or_selection_change_evicts_the_cached_tree() -> None:
    reader, ax, reads, _ = setup()
    first = reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reads.observe(_resized(first))
    reuse.capture(reader, reads, menus=False)
    assert ax.calls == 2 * calls

    second = reuse.capture(reader, reads, menus=False)
    assert second.stats.get(reuse.REUSED)

    selected = axtree.Snapshot(app=dict(first.app), window=first.window, elements=[
        _select(element) if index == 0 else element for index, element in enumerate(first.elements)
    ])
    reads.observe(selected)
    reuse.capture(reader, reads, menus=False)
    assert ax.calls == 3 * calls


def _select(element: axtree.Element) -> axtree.Element:
    return axtree.Element(
        id=element.id,
        role=element.role,
        kind=element.kind,
        label=element.label,
        frame=list(element.frame or [1.0, 2.0, 300.0, 44.0]),
        selected=True,
    )


def test_transient_dialog_open_and_close_evicts_even_with_the_same_final_tree() -> None:
    reader, ax, reads, observers = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    observers.latest().emit("AXSheetCreated", NotificationMetadata(window="A heavy page"))
    observers.latest().emit(
        "AXUIElementDestroyed",
        NotificationMetadata(role="AXSheet", window="A heavy page"),
    )
    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_observer_loss_invalidates_a_cached_ax_tree() -> None:
    reader, ax, reads, _ = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    watch = reads.watch(F.APP["pid"])
    watch.stop()
    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_a_structured_watch_exposes_revisions_for_action_boundaries() -> None:
    _, _, reads, observers = setup()
    reads.watch(F.APP["pid"])
    reads.store(F.APP["pid"], axtree.Snapshot(app=dict(F.APP), window="A heavy page"))
    before = reads.capture_structural(F.APP["pid"], "A heavy page")

    observers.latest().emit("AXWindowResized", NotificationMetadata(window="A heavy page"))

    assert not before.still_matches(reads.state)
    assert reads.delta_since(before).changed == (RevisionKind.GEOMETRY,)
    assert reads.revisions(F.APP["pid"], "A heavy page").geometry == 1
