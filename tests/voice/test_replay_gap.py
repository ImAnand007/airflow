from __future__ import annotations

from collections.abc import Callable, Iterator

import numpy as np
import pytest

from runtime.audio import CHUNK, MAX_QUEUED_CHUNKS, Endpointer, stamped
from runtime.holdbuffer import HoldBuffer
from runtime.holdcapture import mark_ownership
from runtime.replay_gap import ReplayGap
from runtime.safety import StopFlag

LOUD = 0.2
QUIET = 0.0
FRESH = 0.3


class SourceFailure(RuntimeError):
    pass


class RecordingStop:
    def __init__(self, stop_flag: StopFlag | None = None, stop_on_call: int | None = None,
                 is_active: Callable[[int], bool] | None = None) -> None:
        self.chunks: list[object] = []
        self.key_states: list[bool | None] = []
        self._stop_flag = stop_flag
        self._stop_on_call = stop_on_call
        self._is_active = is_active

    def hear(self, chunk: object, is_key_open: bool | None) -> bool:
        self.chunks.append(chunk)
        self.key_states.append(is_key_open)
        if self._stop_flag is not None and self._stop_on_call == len(self.chunks):
            self._stop_flag.set()
        return self._is_active(len(self.chunks)) if self._is_active is not None else False


def signal(level: float) -> np.ndarray:
    return np.full(CHUNK, level, dtype=np.float32)


def owned(level: float, is_held: bool, epoch: int = 1) -> np.ndarray:
    return mark_ownership(stamped(signal(level), 0.08), epoch, is_held)


def read_all(held: HoldBuffer, listener: RecordingStop, stop_flag: StopFlag,
             chunks: list[object]) -> list[bool]:
    return [held.read_during_command(listener, stop_flag) for _ in chunks]


def heard_audio(held: HoldBuffer) -> list[object]:
    return [heard[1] for heard in held.heard_in_order()]


def heard_levels(held: HoldBuffer) -> list[float]:
    return [float(np.asarray(chunk)[0]) for chunk in heard_audio(held)]


def run_source(source: list[object], listener: RecordingStop, stop_flag: StopFlag,
               is_hold: bool = False) -> HoldBuffer:
    held = HoldBuffer(source, is_hold, lambda: True)
    assert read_all(held, listener, stop_flag, source) == [True] * len(source)
    return held


def test_capacity_backlog_is_replayed_in_fifo_order() -> None:
    chunks = [f"chunk-{index}".encode() for index in range(MAX_QUEUED_CHUNKS)]
    held = run_source(chunks, RecordingStop(), StopFlag())

    assert heard_audio(held) == chunks


def test_overflow_discards_the_backlog_without_killing_the_listener() -> None:
    chunks = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    listener = RecordingStop()
    held = run_source(chunks, listener, StopFlag())

    assert len(listener.chunks) == len(chunks)
    assert heard_audio(held) == []


def test_audio_read_after_overflow_is_still_heard_and_discarded() -> None:
    stop_flag = StopFlag()
    listener = RecordingStop(stop_flag, stop_on_call=MAX_QUEUED_CHUNKS + 3)
    chunks = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 4)]
    held = run_source(chunks, listener, stop_flag)

    assert len(listener.chunks) == len(chunks)
    assert stop_flag.is_set()
    assert heard_audio(held) == []


def test_nonhold_recovery_discards_until_default_silence_after_the_gap() -> None:
    silence_chunks = Endpointer().silence_chunks
    prefix = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    source = (
        prefix
        + [signal(LOUD), signal(LOUD)]
        + [signal(QUIET) for _ in range(silence_chunks - 1)]
        + [signal(LOUD)]
        + [signal(QUIET) for _ in range(silence_chunks)]
        + [signal(FRESH), signal(FRESH + 0.05)]
    )
    held = HoldBuffer(source, False, lambda: True)
    listener = RecordingStop()
    stop_flag = StopFlag()

    assert read_all(held, listener, stop_flag, prefix) == [True] * len(prefix)

    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_hold_recovery_discards_until_a_full_key_release_after_the_gap() -> None:
    prefix = [owned(LOUD, True) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    source = (
        prefix
        + [owned(LOUD, True), owned(LOUD, True)]
        + [owned(QUIET, False)]
        + [owned(FRESH, True), owned(FRESH + 0.05, False)]
    )
    held = HoldBuffer(source, True, lambda: True)
    listener = RecordingStop()
    stop_flag = StopFlag()

    assert read_all(held, listener, stop_flag, prefix) == [True] * len(prefix)

    assert listener.key_states == [True] * len(prefix)
    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_source_failure_after_overflow_is_raised_instead_of_ignored() -> None:
    failure = SourceFailure("source failed")

    def source() -> Iterator[np.ndarray]:
        for _ in range(MAX_QUEUED_CHUNKS + 1):
            yield signal(LOUD)
        raise failure

    held = HoldBuffer(source(), False, lambda: True)
    listener = RecordingStop()
    stop_flag = StopFlag()
    prefix = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]

    assert read_all(held, listener, stop_flag, prefix) == [True] * len(prefix)
    assert not held.read_during_command(listener, stop_flag)

    with pytest.raises(SourceFailure) as raised:
        list(held.heard_in_order())

    assert raised.value is failure


def test_source_failure_while_recovering_from_gap_is_raised() -> None:
    failure = SourceFailure("source failed")

    def source() -> Iterator[np.ndarray]:
        for _ in range(MAX_QUEUED_CHUNKS + 1):
            yield signal(LOUD)
        yield signal(LOUD)
        raise failure

    prefix = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    held = HoldBuffer(source(), False, lambda: True)
    listener = RecordingStop()
    stop_flag = StopFlag()

    assert read_all(held, listener, stop_flag, prefix) == [True] * len(prefix)

    with pytest.raises(SourceFailure) as raised:
        list(held.heard_in_order())

    assert raised.value is failure


def test_nonhold_boundary_during_command_resumes_fifo_in_order() -> None:
    silence_chunks = Endpointer().silence_chunks
    fresh = [signal(FRESH), signal(FRESH + 0.02), signal(FRESH + 0.04)]
    source = (
        [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
        + [signal(LOUD)]
        + [signal(QUIET) for _ in range(silence_chunks)]
        + fresh
    )
    listener = RecordingStop()
    held = run_source(source, listener, StopFlag())

    assert len(listener.chunks) == len(source)
    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.02, FRESH + 0.04])


def test_hold_key_release_during_command_resumes_fifo_in_order() -> None:
    prefix = [owned(LOUD, True) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    source = (
        prefix
        + [owned(LOUD, True), owned(QUIET, False)]
        + [owned(FRESH, True), owned(FRESH + 0.05, False)]
    )
    listener = RecordingStop()
    held = run_source(source, listener, StopFlag(), is_hold=True)

    assert listener.key_states == [True] * (MAX_QUEUED_CHUNKS + 2) + [False, True, False]
    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_active_stop_listener_still_advances_recovery_during_command() -> None:
    silence_chunks = Endpointer().silence_chunks
    prefix = [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
    quiet = [signal(QUIET) for _ in range(silence_chunks)]
    fresh = [signal(FRESH), signal(FRESH + 0.05)]
    source = prefix + quiet + fresh
    listening_end = len(prefix) + len(quiet)
    listener = RecordingStop(is_active=lambda call: len(prefix) < call <= listening_end)
    held = run_source(source, listener, StopFlag())

    assert len(listener.chunks) == len(source)
    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_fresh_audio_after_idle_before_overflow_is_kept() -> None:
    source = [signal(QUIET) for _ in range(MAX_QUEUED_CHUNKS)]
    source += [signal(FRESH), signal(FRESH + 0.05)]
    held = run_source(source, RecordingStop(), StopFlag())

    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_hold_fresh_audio_after_key_release_before_overflow_is_kept() -> None:
    source = [owned(LOUD, True) for _ in range(MAX_QUEUED_CHUNKS - 1)]
    source += [owned(QUIET, False), owned(FRESH, True), owned(FRESH + 0.05, True)]
    held = run_source(source, RecordingStop(), StopFlag(), is_hold=True)

    assert heard_levels(held) == pytest.approx([FRESH, FRESH + 0.05])


def test_interrupted_silence_during_command_does_not_resume_recovery_early() -> None:
    silence_chunks = Endpointer().silence_chunks
    source = (
        [signal(LOUD) for _ in range(MAX_QUEUED_CHUNKS + 1)]
        + [signal(QUIET) for _ in range(silence_chunks - 1)]
        + [signal(LOUD)]
        + [signal(QUIET) for _ in range(silence_chunks - 1)]
        + [signal(FRESH)]
        + [signal(QUIET) for _ in range(silence_chunks)]
        + [signal(FRESH + 0.05)]
    )
    held = run_source(source, RecordingStop(), StopFlag())

    assert heard_levels(held) == pytest.approx([FRESH + 0.05])


def test_short_quiet_fragments_accumulate_to_the_required_quiet_samples() -> None:
    gap = ReplayGap(is_hold=False)
    fragment_size = CHUNK // 4
    required_fragments = Endpointer().silence_chunks * 4
    fragments = [np.zeros(fragment_size, dtype=np.float32) for _ in range(required_fragments)]

    results = [gap.is_safe_boundary(fragment, None) for fragment in fragments]

    assert results == [False] * (required_fragments - 1) + [True]


@pytest.mark.parametrize(
    "invalid_chunk",
    [
        np.array([], dtype=np.float32),
        "not a waveform",
        np.array([[QUIET, QUIET]], dtype=np.float32),
        np.array([QUIET, np.nan], dtype=np.float32),
        np.array([QUIET, np.inf], dtype=np.float32),
        signal(LOUD),
    ],
)
def test_invalid_chunk_resets_the_quiet_sample_streak(invalid_chunk: object) -> None:
    silence_chunks = Endpointer().silence_chunks
    gap = ReplayGap(is_hold=False)
    for _ in range(silence_chunks - 1):
        assert not gap.is_safe_boundary(signal(QUIET), None)

    assert not gap.is_safe_boundary(invalid_chunk, None)

    for _ in range(silence_chunks - 1):
        assert not gap.is_safe_boundary(signal(QUIET), None)

    assert gap.is_safe_boundary(signal(QUIET), None)


def test_hold_gap_requires_key_release_regardless_of_quiet_samples() -> None:
    gap = ReplayGap(is_hold=True)
    silence_chunks = Endpointer().silence_chunks

    for _ in range(silence_chunks + 1):
        assert not gap.is_safe_boundary(signal(QUIET), True)

    assert gap.is_safe_boundary(signal(QUIET), False)
