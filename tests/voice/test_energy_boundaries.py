from __future__ import annotations

import numpy as np
import pytest

from runtime.audio import CHUNK, SR, Endpointer

SPEECH_LEVEL = 0.2
NOISE_LEVELS = (0.002, 0.01)
NOISE_SETTLE_CHUNKS = 80
REQUIRED_SPEECH_CHUNKS = 2
REQUIRED_SILENCE_CHUNKS = 5
CHUNK_DURATION_MS = 80
SIGNAL_AMPLITUDE = 0.3
SIGNAL_FREQUENCY_IN_HERTZ = 220
SUSTAINED_CHUNKS = 50


def constant_chunk(level: float) -> np.ndarray:
    """Build one 80 ms chunk whose samples all have the given level."""
    return np.full(CHUNK, level, dtype=np.float32)


def synthetic_tone_chunks(chunk_count: int) -> list[np.ndarray]:
    """Build consecutive 80 ms chunks of a sustained sine tone."""
    sample_count = chunk_count * CHUNK
    sample_times = np.arange(sample_count, dtype=np.float64) / SR
    waveform = np.sin(2 * np.pi * SIGNAL_FREQUENCY_IN_HERTZ * sample_times) * SIGNAL_AMPLITUDE
    tone = waveform.astype(np.float32)

    return [tone[offset:offset + CHUNK] for offset in range(0, sample_count, CHUNK)]


def test_speech_starts_exactly_on_the_second_loud_chunk() -> None:
    endpointer = Endpointer()
    speech_chunk = constant_chunk(SPEECH_LEVEL)

    events = [endpointer.feed(speech_chunk) for _ in range(REQUIRED_SPEECH_CHUNKS)]

    assert events == [None, "start"]
    assert endpointer.in_speech


@pytest.mark.parametrize("noise_level", NOISE_LEVELS)
def test_speech_ends_exactly_after_the_silence_boundary_over_each_steady_noise_floor(
    noise_level: float,
) -> None:
    endpointer = Endpointer()
    noise_chunk = constant_chunk(noise_level)
    speech_chunk = constant_chunk(SPEECH_LEVEL)

    settling_events = [endpointer.feed(noise_chunk) for _ in range(NOISE_SETTLE_CHUNKS)]
    speech_events = [endpointer.feed(speech_chunk) for _ in range(REQUIRED_SPEECH_CHUNKS)]
    quiet_events = [endpointer.feed(noise_chunk) for _ in range(REQUIRED_SILENCE_CHUNKS)]

    assert settling_events == [None] * NOISE_SETTLE_CHUNKS
    assert speech_events == [None, "start"]
    assert quiet_events == [None] * (REQUIRED_SILENCE_CHUNKS - 1) + ["end"]
    assert not endpointer.in_speech


def test_a_quiet_gap_shorter_than_the_threshold_does_not_end_speech() -> None:
    endpointer = Endpointer()
    speech_chunk = constant_chunk(SPEECH_LEVEL)
    quiet_chunk = constant_chunk(0.0)
    for _ in range(REQUIRED_SPEECH_CHUNKS):
        endpointer.feed(speech_chunk)

    gap_events = [endpointer.feed(quiet_chunk) for _ in range(REQUIRED_SILENCE_CHUNKS - 1)]
    quiet_ms_in_gap = endpointer.quiet_ms
    resume_event = endpointer.feed(speech_chunk)
    quiet_ms_after_resume = endpointer.quiet_ms

    assert gap_events == [None] * (REQUIRED_SILENCE_CHUNKS - 1)
    assert quiet_ms_in_gap == (REQUIRED_SILENCE_CHUNKS - 1) * CHUNK_DURATION_MS
    assert resume_event is None
    assert quiet_ms_after_resume == 0.0
    assert endpointer.in_speech


def test_a_sustained_synthetic_signal_never_triggers_an_early_end() -> None:
    endpointer = Endpointer()
    chunks = synthetic_tone_chunks(SUSTAINED_CHUNKS)

    events = [endpointer.feed(chunk) for chunk in chunks]

    assert events[0] is None
    assert events[1] == "start"
    assert all(event is None for event in events[2:])
    assert endpointer.in_speech
    assert endpointer.quiet_ms == 0.0


def test_the_endpointer_recovers_after_an_utterance_ends() -> None:
    endpointer = Endpointer()
    speech_chunk = constant_chunk(SPEECH_LEVEL)
    quiet_chunk = constant_chunk(0.0)
    for _ in range(REQUIRED_SPEECH_CHUNKS):
        endpointer.feed(speech_chunk)

    end_events = [endpointer.feed(quiet_chunk) for _ in range(REQUIRED_SILENCE_CHUNKS)]

    assert end_events[-1] == "end"
    assert not endpointer.in_speech

    next_events = [endpointer.feed(speech_chunk) for _ in range(REQUIRED_SPEECH_CHUNKS)]

    assert next_events == [None, "start"]
    assert endpointer.in_speech


def test_reset_discards_an_unfinished_utterance_before_the_next_command() -> None:
    endpointer = Endpointer()
    speech_chunk = constant_chunk(SPEECH_LEVEL)
    for _ in range(REQUIRED_SPEECH_CHUNKS):
        endpointer.feed(speech_chunk)
    endpointer.feed(constant_chunk(0.0))
    assert endpointer.in_speech and endpointer.speech_end_time is not None

    endpointer.reset()

    assert not endpointer.in_speech
    assert endpointer.quiet_ms == 0.0
    assert endpointer.speech_end_time is None

    next_events = [endpointer.feed(speech_chunk) for _ in range(REQUIRED_SPEECH_CHUNKS)]

    assert next_events == [None, "start"]
    assert endpointer.in_speech


def test_close_ends_the_current_command_and_the_next_command_starts_clean() -> None:
    endpointer = Endpointer()
    speech_chunk = constant_chunk(SPEECH_LEVEL)
    for _ in range(REQUIRED_SPEECH_CHUNKS):
        endpointer.feed(speech_chunk)
    speech_end_time = endpointer.speech_end_time
    assert speech_end_time is not None

    event = endpointer.close()

    assert event == "end"
    assert not endpointer.in_speech
    assert endpointer.speech_end_time == speech_end_time

    next_events = [endpointer.feed(speech_chunk) for _ in range(REQUIRED_SPEECH_CHUNKS)]

    assert next_events == [None, "start"]
