from __future__ import annotations

from PIL import Image, ImageDraw

from runtime.frames.encode import DEFAULT_THUMBNAIL_LONGEST_EDGE, grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.schema import FramePolicy, Thumbnail

WINDOW_SIZE = (1512, 982)
CHANGED_AT = (400, 300)
CHANGED_SIZE = 16
BADGE_GRAY = 40
LONG_HEARTBEAT = 3600.0


class Clock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        """The current fake time."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the fake time forward."""
        self.now += seconds


def policy(heartbeat_in_seconds: float = LONG_HEARTBEAT) -> FramePolicy:
    return FramePolicy(longest_edge_in_pixels=1024, jpeg_quality=70, change_threshold=2.0,
                       heartbeat_in_seconds=heartbeat_in_seconds)


def window() -> Image.Image:
    return Image.new("RGB", WINDOW_SIZE, (BADGE_GRAY, BADGE_GRAY, BADGE_GRAY))


def thumbnail_of(image: Image.Image) -> Thumbnail:
    return grayscale_thumbnail(image, DEFAULT_THUMBNAIL_LONGEST_EDGE, 0.0)


def with_changed_region(image: Image.Image) -> Image.Image:
    changed = image.copy()
    left, top = CHANGED_AT
    ImageDraw.Draw(changed).rectangle([left, top, left + CHANGED_SIZE, top + CHANGED_SIZE],
                                      fill=(255, 255, 255))
    return changed


def test_the_first_thumbnail_is_always_kept() -> None:
    gate = ChangeGate(policy())

    decision = gate.decide(thumbnail_of(window()))

    assert decision.should_keep
    assert decision.changed_box is None


def test_an_unchanged_window_is_skipped_before_the_heartbeat() -> None:
    gate = ChangeGate(policy(), clock=Clock())
    gate.decide(thumbnail_of(window()))

    decision = gate.decide(thumbnail_of(window()))

    assert not decision.should_keep
    assert decision.changed_box is None


def test_an_unchanged_window_is_kept_after_the_heartbeat() -> None:
    clock = Clock()
    gate = ChangeGate(policy(heartbeat_in_seconds=2.5), clock=clock)
    gate.decide(thumbnail_of(window()))
    clock.advance(2.5)

    decision = gate.decide(thumbnail_of(window()))

    assert decision.should_keep


def test_a_skipped_window_keeps_its_heartbeat_timer() -> None:
    clock = Clock()
    gate = ChangeGate(policy(heartbeat_in_seconds=2.5), clock=clock)
    gate.decide(thumbnail_of(window()))
    clock.advance(1.0)
    assert not gate.decide(thumbnail_of(window())).should_keep

    clock.advance(1.5)

    assert gate.decide(thumbnail_of(window())).should_keep


def test_a_sixteen_by_sixteen_change_is_detected_by_a_single_cell() -> None:
    gate = ChangeGate(policy())
    gate.decide(thumbnail_of(window()))

    decision = gate.decide(thumbnail_of(with_changed_region(window())))

    assert decision.should_keep
    assert decision.mean_difference < 2.0


def test_the_changed_box_locates_the_changed_region() -> None:
    gate = ChangeGate(policy())
    gate.decide(thumbnail_of(window()))
    thumbnail = thumbnail_of(with_changed_region(window()))

    decision = gate.decide(thumbnail)

    assert decision.changed_box is not None
    left, top, right, bottom = thumbnail.source_box(decision.changed_box)
    assert left <= CHANGED_AT[0] and top <= CHANGED_AT[1]
    assert right >= CHANGED_AT[0] + CHANGED_SIZE and bottom >= CHANGED_AT[1] + CHANGED_SIZE


def test_a_change_of_the_whole_window_is_detected() -> None:
    gate = ChangeGate(policy())
    gate.decide(thumbnail_of(window()))
    white = Image.new("RGB", WINDOW_SIZE, (255, 255, 255))

    decision = gate.decide(thumbnail_of(white))

    assert decision.should_keep
    assert decision.changed_box is not None


def test_a_window_that_starts_changed_is_kept_again_after_the_last_change() -> None:
    gate = ChangeGate(policy())
    gate.decide(thumbnail_of(window()))
    assert gate.decide(thumbnail_of(with_changed_region(window()))).should_keep

    decision = gate.decide(thumbnail_of(with_changed_region(window())))

    assert not decision.should_keep
