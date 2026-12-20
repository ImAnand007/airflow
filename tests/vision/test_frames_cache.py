from __future__ import annotations

import pytest

from runtime.frames.cache import FrameCache
from runtime.frames.schema import Frame, FrameKey


def frame(signature: str) -> Frame:
    return Frame(jpeg=signature.encode(), width=100, height=50, scale=0.5, signature=signature,
                 captured_at=1.0)


def key(signature: str, process_id: int = 7, window_number: int = 42) -> FrameKey:
    return FrameKey(process_id=process_id, window_number=window_number, signature=signature)


def test_a_held_frame_is_returned_for_the_same_window_and_content() -> None:
    cache = FrameCache()
    held = frame("a")
    cache.put(key("a"), held)

    assert cache.get(key("a")) is held


def test_a_frame_is_not_returned_for_another_signature() -> None:
    cache = FrameCache()
    cache.put(key("a"), frame("a"))

    assert cache.get(key("b")) is None


def test_a_frame_is_not_returned_for_another_window() -> None:
    cache = FrameCache()
    cache.put(key("a", window_number=42), frame("a"))

    assert cache.get(key("a", window_number=43)) is None


def test_a_frame_is_not_returned_for_another_process() -> None:
    cache = FrameCache()
    cache.put(key("a", process_id=7), frame("a"))

    assert cache.get(key("a", process_id=8)) is None


def test_putting_again_replaces_the_held_frame() -> None:
    cache = FrameCache()
    cache.put(key("a"), frame("a"))

    replacement = frame("a")
    cache.put(key("a"), replacement)

    assert cache.get(key("a")) is replacement


def test_the_least_recently_used_frame_is_dropped_at_capacity() -> None:
    cache = FrameCache(capacity=2)
    cache.put(key("a"), frame("a"))
    cache.put(key("b"), frame("b"))

    cache.put(key("c"), frame("c"))

    assert cache.get(key("a")) is None
    assert cache.get(key("b")) is not None
    assert cache.get(key("c")) is not None


def test_reading_a_frame_keeps_it_from_being_dropped() -> None:
    cache = FrameCache(capacity=2)
    cache.put(key("a"), frame("a"))
    cache.put(key("b"), frame("b"))
    cache.get(key("a"))

    cache.put(key("c"), frame("c"))

    assert cache.get(key("a")) is not None
    assert cache.get(key("b")) is None


def test_a_cache_needs_at_least_one_slot() -> None:
    with pytest.raises(ValueError):
        FrameCache(capacity=0)
