from __future__ import annotations

import pytest

from runtime import reuse
from runtime.executor import Executor
from runtime.plancontext import snapshot_is_current
from tests.accessibility.test_reuse import setup
from tests.support.axfakes import heavy_page


@pytest.mark.parametrize("change", ["window", "page", "url", "removed"])
def test_cached_and_fresh_reads_reject_the_same_target_changes(change: str) -> None:
    nodes = heavy_page()
    reader, backend, reads, _ = setup(nodes)
    initial = reuse.capture(reader, reads, menus=False)
    before = backend.calls
    cached = reuse.capture(reader, reads, menus=False)
    assert cached.stats[reuse.REUSED] and backend.calls == before
    executor = Executor(reader, dry_run=True)

    if change == "window":
        nodes["other"] = dict(nodes["window"])
        nodes["app"]["AXFocusedWindow"] = "other"
    elif change == "page":
        nodes["other"] = dict(nodes["web"])
        nodes["scroll"]["AXChildren"] = ["other"]
    elif change == "url":
        nodes["web"]["AXURL"] = "https://example.org/changed"
    else:
        nodes["scroll"]["AXChildren"] = []

    assert not executor._front_same(initial)
    assert not executor._front_same(cached)
    assert not snapshot_is_current(cached, reader)


def test_a_valid_cached_read_keeps_its_identity_across_caller_changes() -> None:
    reader, _, reads, _ = setup()
    initial = reuse.capture(reader, reads, menus=False)
    binding, initial.binding = initial.binding, None
    assert binding is not None
    cached = reuse.capture(reader, reads, menus=False)

    assert cached.binding == binding
    assert snapshot_is_current(cached, reader)
    assert Executor(reader, dry_run=True)._front_same(cached)
    cached.binding = None
    assert reuse.capture(reader, reads, menus=False).binding == binding


def test_empty_and_populated_frames_are_isolated_for_every_caller() -> None:
    reader, _, reads, _ = setup()
    snap = reuse.capture(reader, reads, menus=False)
    snap.elements[0].frame = []
    ordinary = snap.elements[1].frame
    assert ordinary
    cloned = reuse._copy(snap)

    cloned.elements[0].frame.append(4)
    cloned.elements[1].frame[0] = -42
    cloned.elements[1].label = "mutated"
    assert snap.elements[0].frame == []
    assert ordinary[0] != -42 and snap.elements[1].label != "mutated"
    assert cloned.get(cloned.elements[1].id) is cloned.elements[1]
    assert cloned.elements[1].handle is snap.elements[1].handle
